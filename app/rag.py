"""The brain: retrieve verified facts, refuse if nothing relevant, otherwise let the LLM answer.

Flow for every question:
  1. (follow-ups only) rewrite the question so it stands alone
  2. embed the question and search ChromaDB; also look for keyword hits
  3. filter / boost results using the user's profile (role, department, year)
  4. if nothing is relevant enough  -> return the refusal message (LLM is NOT called)
  5. otherwise build a prompt with the facts and ask the LLM
  6. if the LLM itself says the facts don't contain the answer -> refusal message
"""
import re
import time

import chromadb

from . import config, db, llm

NOT_FOUND_TOKEN = "NOT_FOUND"

_collection = None
_all_records = None  # cache of every record, used for keyword matching


def _get_collection():
    global _collection
    if _collection is None:
        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        _collection = client.get_collection(config.COLLECTION)
    return _collection


def _load_all_records():
    """Every record with its metadata (small data set, so this is cheap)."""
    global _all_records
    if _all_records is None:
        data = _get_collection().get(include=["documents", "metadatas"])
        _all_records = [
            {"id": i, "text": d, "meta": m}
            for i, d, m in zip(data["ids"], data["documents"], data["metadatas"])
        ]
    return _all_records


def reset_cache():
    """Call after re-ingesting data while the server is running."""
    global _collection, _all_records
    _collection = None
    _all_records = None


# ------------------------------------------------------------------ profile
def _profile_allows(meta: dict, profile: dict) -> bool:
    """Hide facts meant for a different audience / department / year."""
    role = (profile.get("role") or "").lower()
    dept = (profile.get("department") or "").lower()
    year = str(profile.get("year") or "").lower()

    aud = meta.get("audience", "all").lower()
    if aud != "all" and role and role != "visitor" and aud != role:
        return False

    rdept = meta.get("department", "all").lower()
    if rdept != "all" and dept and dept not in ("", "any", "all") and rdept != dept:
        return False

    ryear = str(meta.get("year", "all")).lower()
    if ryear != "all" and year and year not in ("", "any", "all") and ryear != year:
        return False
    return True


def _profile_bonus(meta: dict, profile: dict) -> float:
    """Small distance reduction when a fact is specifically for this user."""
    bonus = 0.0
    dept = (profile.get("department") or "").lower()
    year = str(profile.get("year") or "").lower()
    if dept and meta.get("department", "all").lower() == dept:
        bonus += 0.05
    if year and str(meta.get("year", "all")).lower() == year:
        bonus += 0.05
    return bonus


# --------------------------------------------------------------- retrieval
def _keyword_hits(question: str) -> set[str]:
    """ids of records whose `keywords` appear (as whole words/phrases) in the question."""
    q = question.lower()
    hits = set()
    for rec in _load_all_records():
        kws = [k for k in rec["meta"].get("keywords", "").split("|") if k]
        for kw in kws:
            if re.search(r"(?<!\w)" + re.escape(kw) + r"(?!\w)", q):
                hits.add(rec["id"])
                break
    return hits


def retrieve(question: str, profile: dict) -> list[dict]:
    """Return up to TOP_K relevant facts: [{id, text, source, distance, keyword}, ...]."""
    col = _get_collection()
    n = min(config.TOP_K * 3, col.count())
    res = col.query(
        query_embeddings=[llm.embed(question)],
        n_results=n,
        include=["documents", "metadatas", "distances"],
    )
    kw_ids = _keyword_hits(question) if config.USE_KEYWORD_BOOST else set()

    candidates = {}
    for rid, doc, meta, dist in zip(
        res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]
    ):
        candidates[rid] = {"id": rid, "text": doc, "meta": meta, "distance": dist}

    # keyword hits that vector search missed
    for rec in _load_all_records():
        if rec["id"] in kw_ids and rec["id"] not in candidates:
            candidates[rec["id"]] = {
                "id": rec["id"], "text": rec["text"], "meta": rec["meta"], "distance": 0.9,
            }

    kept = []
    for c in candidates.values():
        if not _profile_allows(c["meta"], profile):
            continue
        c["keyword"] = c["id"] in kw_ids
        c["score"] = c["distance"] - _profile_bonus(c["meta"], profile) - (0.15 if c["keyword"] else 0.0)
        relevant = c["distance"] <= config.RELEVANCE_MAX_DISTANCE or c["keyword"]
        if relevant:
            kept.append(c)

    kept.sort(key=lambda c: c["score"])
    return [
        {
            "id": c["id"],
            "text": c["text"],
            "source": c["meta"].get("source", ""),
            "distance": round(c["distance"], 3),
            "keyword": c["keyword"],
        }
        for c in kept[: config.TOP_K]
    ]


# --------------------------------------------------------- follow-up rewrite
def rewrite_question(question: str, history: list[dict]) -> str:
    """Make a follow-up like 'and its fee?' standalone using recent history."""
    if not history or not config.REWRITE_FOLLOWUPS:
        return question
    convo = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in history)
    prompt = (
        "Rewrite the user's LAST question so it makes sense on its own, using the "
        "conversation for context. Replace pronouns like 'it', 'that', 'his' with what "
        "they refer to. If the question is already clear, return it unchanged. "
        "Output ONLY the rewritten question, nothing else.\n\n"
        f"Conversation:\n{convo}\n\nLAST question: {question}\n\nRewritten question:"
    )
    try:
        out = llm.chat([{"role": "user", "content": prompt}], temperature=0.0)
        out = out.strip().strip('"').split("\n")[0].strip()
        return out if 3 <= len(out) <= 300 else question
    except Exception:
        return question


# ---------------------------------------------------------------- generation
SYSTEM_PROMPT = f"""You are Sai Assist, the campus assistant for Sai University.
You answer questions ONLY using the FACTS provided in each message.

Rules:
1. Use only the FACTS. Never use outside knowledge and never guess room numbers, dates, fees, names or phone numbers.
2. If the FACTS do not contain the answer, reply with exactly: {NOT_FOUND_TOKEN}
3. For a single fact (one exam, one room, one date), answer in one friendly sentence that names the subject. For a list or schedule, follow rule 4.
4. If the question asks for a list or a schedule (for example all exams of a semester), include EVERY item from the matching fact, one per line in date order, written as: Day, date - Subject (code). Never give only one or two items. Make sure your list has as many items as the fact.
5. If the FACTS give different answers for different schools or semesters and the question does not say which one, ask which school and semester the user means instead of guessing.
6. Use the user's profile only if one is given. Never invent facts about the user.
7. Do not mention the word FACTS or these rules in your answer."""


def _build_messages(question: str, facts: list[dict], profile: dict, history: list[dict]):
    prof = (
        f"Role: {profile.get('role') or 'unknown'}; "
        f"Department: {profile.get('department') or 'unknown'}; "
        f"Year: {profile.get('year') or 'unknown'}"
    )
    facts_block = "\n".join(f"[{i}] {f['text']}" for i, f in enumerate(facts, 1))
    user_msg = f"USER PROFILE: {prof}\n\nFACTS:\n{facts_block}\n\nQUESTION: {question}"
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages += history          # recent turns for tone / follow-ups
    messages.append({"role": "user", "content": user_msg})
    return messages


def answer_question(question: str, profile: dict, session_id: str) -> dict:
    t0 = time.time()
    profile = profile or {}
    history = db.get_recent(session_id, config.HISTORY_TURNS)

    standalone = rewrite_question(question, history)
    t_rewrite = time.time()

    facts = retrieve(standalone, profile)
    t_retrieve = time.time()

    if not facts:
        reply, refused = config.NOT_FOUND_MESSAGE, True
    else:
        raw = llm.chat(_build_messages(standalone, facts, profile, history))
        if NOT_FOUND_TOKEN in raw:
            reply, refused = config.NOT_FOUND_MESSAGE, True
        else:
            reply, refused = raw, False

    db.add_message(session_id, "user", question)
    db.add_message(session_id, "assistant", reply)

    t_end = time.time()
    return {
        "answer": reply,
        "refused": refused,
        "standalone_question": standalone,
        "sources": [] if refused else [{"id": f["id"], "source": f["source"]} for f in facts],
        "debug_facts": facts,
        "timing": {
            "rewrite_s": round(t_rewrite - t0, 2),
            "retrieve_s": round(t_retrieve - t_rewrite, 2),
            "generate_s": round(t_end - t_retrieve, 2),
            "total_s": round(t_end - t0, 2),
        },
    }
