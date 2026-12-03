"""Evaluation for Sai Assist. Run from the sai-assist folder (Ollama must be running).

    python -m eval.make_questions                 # (once) builds eval/questions.csv, 100 scored questions
    python -m eval.run_eval retrieval             # FAST (no LLM): keyword vs vector vs hybrid + threshold sweep
    python -m eval.run_eval full --split dev      # whole pipeline on the 30 tuning questions
    python -m eval.run_eval full --split test     # whole pipeline on the 70 final questions  (run ONCE)
    python -m eval.run_eval baseline --split test # plain Llama, no facts, same questions
    python -m eval.run_eval all --split test      # retrieval + full + baseline + eval/results/REPORT.md

Options for `full`:
    --no-direct     switch off the direct-timetable shortcut (measures the LLM itself on long lists)
    --no-rewrite    switch off follow-up rewriting (shows why the rewrite step is needed)
    --tag NAME      name of this run in the result files (default: full)

How questions are scored (simple, so you can explain it):
    answerable / followup : PASS if the bot did not refuse AND every `expected` item is in the answer
                            (whole-word, case-insensitive; `|` = and, `/` = or).
    not_in_data           : PASS if the bot refused (hallucination = it answered anyway).
    context rows          : setup turn of a follow-up pair; asked but not scored.
String matching can be wrong in both directions, so open the results CSV and look at every row
with needs_review = yes before you quote numbers; change `pass` by hand if the bot was right/wrong.
"""
import argparse
import csv
import math
import re
import statistics
import sys
import time
import uuid
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, db, llm, rag  # noqa: E402

QUESTIONS = ROOT / "eval" / "questions.csv"
OUTDIR = ROOT / "eval" / "results"
SCORED = ("answerable", "not_in_data", "followup")
REFUSAL_PHRASES = re.compile(
    r"don't have|do not have|not (?:available|provided|mentioned|included)|no information|"
    r"cannot (?:find|answer|provide)|can't (?:find|answer|provide)|unable to|"
    r"i'm not sure|i am not sure|i don't know|not able to", re.I)


# ------------------------------------------------------------------ helpers
def load_rows(split):
    with open(QUESTIONS, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if split != "all":
        rows = [r for r in rows if r["split"] == split]
    return rows


def token_ok(token, answer):
    alts = [a.strip() for a in token.split("/") if a.strip()]
    return any(re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", answer, re.I) for a in alts)


def matches_expected(expected, answer):
    toks = [t for t in expected.split("|") if t.strip()]
    return all(token_ok(t, answer) for t in toks)


def looks_like_refusal(answer):
    return bool(REFUSAL_PHRASES.search(answer))


def wilson(k, n, z=1.96):
    """95% confidence interval for a proportion (honest with small samples)."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def pct(k, n):
    if n == 0:
        return "n/a"
    lo, hi = wilson(k, n)
    return f"{100*k/n:.1f}% ({k}/{n}, 95% CI {100*lo:.0f}-{100*hi:.0f}%)"


def pctile(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(math.ceil(q * len(xs))) - 1)] if xs else 0.0


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def md_table(header, body):
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in body]
    return "\n".join(out)


def cache_embeddings():
    """Embed each distinct question once, even when we try many settings."""
    memo = {}
    real = llm.embed

    def cached(text, kind="query"):
        key = (text, kind)
        if key not in memo:
            memo[key] = real(text, kind)
        return memo[key]
    llm.embed = cached


# ------------------------------------------------------------ retrieval modes
def retrieve_keyword_only(question):
    """Keyword matching only: rank records by the longest keyword found in the question."""
    q = question.lower()
    scored = []
    for rec in rag._load_all_records():
        best = 0
        for kw in [k for k in rec["meta"].get("keywords", "").split("|") if k]:
            if re.search(r"(?<!\w)" + re.escape(kw) + r"(?!\w)", q):
                best = max(best, len(kw))
        if best:
            scored.append((best, rec["id"]))
    scored.sort(key=lambda t: (-t[0], t[1]))
    return [{"id": i} for _, i in scored[: config.TOP_K]]


def retrieve_mode(mode, question):
    if mode == "keyword":
        return retrieve_keyword_only(question)
    old = config.USE_KEYWORD_BOOST
    config.USE_KEYWORD_BOOST = (mode == "hybrid")
    try:
        return rag.retrieve(question, {})
    finally:
        config.USE_KEYWORD_BOOST = old


def retrieval_scores(rows, mode):
    ans = [r for r in rows if r["category"] == "answerable"]
    nid = [r for r in rows if r["category"] == "not_in_data"]
    hit = 0
    for r in ans:
        ids = {f["id"] for f in retrieve_mode(mode, r["question"])}
        hit += bool(ids & set(r["gold_ids"].split("|")))
    empty = sum(1 for r in nid if not retrieve_mode(mode, r["question"]))
    return hit, len(ans), empty, len(nid)


def run_retrieval(split):
    """No LLM calls (only the small embedding model), so this takes about a minute."""
    cache_embeddings()
    rows = load_rows(split)
    out = []
    modes = [("keyword", "Keyword only"), ("vector", "Vector only"), ("hybrid", "Hybrid (ours)")]
    body = []
    for mode, label in modes:
        h, na, e, nn = retrieval_scores(rows, mode)
        body.append([label, pct(h, na), pct(e, nn)])
        print(f"  {label:14s} hit@{config.TOP_K}: {h}/{na}   empty on not_in_data: {e}/{nn}")
    out.append("### Retrieval: which search method finds the right fact?\n")
    out.append("Hit rate = the correct record is among the top "
               f"{config.TOP_K} retrieved facts (answerable questions). "
               "'Nothing retrieved' = share of not-in-data questions where retrieval returned "
               "nothing, so the bot refuses without calling the LLM (higher is better).\n")
    out.append(md_table(["Method", f"Hit rate (top {config.TOP_K})", "Nothing retrieved on not-in-data"], body))

    # threshold sweep (vector only and hybrid)
    old = config.RELEVANCE_MAX_DISTANCE
    sweep = []
    for t in [0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70]:
        config.RELEVANCE_MAX_DISTANCE = t
        row = [f"{t:.2f}" + (" (current)" if abs(t - old) < 1e-9 else "")]
        for mode in ("vector", "hybrid"):
            h, na, e, nn = retrieval_scores(rows, mode)
            row += [f"{100*h/max(na,1):.0f}%", f"{100*e/max(nn,1):.0f}%"]
        sweep.append(row)
        print("  threshold", row)
    config.RELEVANCE_MAX_DISTANCE = old
    out.append("\n### Distance threshold sweep\n")
    out.append("A higher threshold lets more facts through: hit rate goes up but the bot refuses "
               "less. Pick the value where both are good.\n")
    out.append(md_table(["Threshold", "Vector: hit rate", "Vector: nothing retrieved on not-in-data",
                         "Hybrid: hit rate", "Hybrid: nothing retrieved on not-in-data"], sweep))
    text = "\n".join(out) + "\n"
    OUTDIR.mkdir(parents=True, exist_ok=True)
    (OUTDIR / f"retrieval_{split}.md").write_text(text, encoding="utf-8")
    print(f"saved {OUTDIR / f'retrieval_{split}.md'}")
    return text


# ----------------------------------------------------------------- full pipeline
def run_full(split, tag, no_direct=False, no_rewrite=False):
    db.init_db()
    rows = load_rows(split)
    if no_direct and hasattr(rag, "_direct_timetable"):
        rag._direct_timetable = lambda q: None
    if no_rewrite:
        config.REWRITE_FOLLOWUPS = False
    sessions, results = {}, []
    t_start = time.time()
    for n, row in enumerate(rows, 1):
        key = row["session"] or f"solo_{row['id']}"
        sessions.setdefault(key, "eval_" + uuid.uuid4().hex[:8])
        try:
            out = rag.answer_question(row["question"], {}, sessions[key])
        except Exception as e:                     # keep going, record the error
            out = {"answer": f"ERROR: {e}", "refused": False, "standalone_question": "",
                   "debug_facts": [], "timing": {"total_s": 0.0}}
        res = score_row(row, out)
        results.append(res)
        tag_s = "     " if row["category"] == "context" else ("PASS " if res["pass"] else "FAIL ")
        print(f"[{n}/{len(rows)}] {tag_s}({res['seconds']}s) {row['question']}")
    for sid in sessions.values():
        db.clear_session(sid)
    write_csv(OUTDIR / f"{tag}_{split}_results.csv", results)
    text = summarise(results, f"Full pipeline ({tag}, split={split})", time.time() - t_start)
    (OUTDIR / f"{tag}_{split}_summary.md").write_text(text, encoding="utf-8")
    print("\n" + text)
    print(f"saved to {OUTDIR}")
    return results, text


def score_row(row, out):
    ans = out["answer"]
    cat = row["category"]
    refused = bool(out["refused"])
    refusal_by = "pipeline" if refused else ""
    if not refused and cat == "not_in_data" and looks_like_refusal(ans):
        refused, refusal_by = True, "phrase"
    retrieved = [f["id"] for f in out.get("debug_facts", [])]
    gold = [g for g in row["gold_ids"].split("|") if g]
    hit = bool(set(gold) & set(retrieved)) if gold else ""
    if cat == "not_in_data":
        ok = refused
    elif cat in ("answerable", "followup"):
        ok = (not refused) and matches_expected(row["expected"], ans)
    else:
        ok = ""                                   # context rows are not scored
    review = ""
    if cat == "not_in_data" and not refused:
        review = "yes"        # bot answered something it should not know: read it
    elif cat in ("answerable", "followup") and not ok:
        review = "yes"        # string match failed: maybe a correct answer worded differently
    return {**row, "answer": ans, "refused": refused, "refusal_by": refusal_by,
            "pass": ok, "retrieval_hit": hit, "retrieved_ids": "|".join(retrieved),
            "rewritten": out.get("standalone_question", ""), "seconds": out["timing"]["total_s"],
            "needs_review": review}


def summarise(results, title, wall_s=None):
    scored = [r for r in results if r["category"] in SCORED]
    by = defaultdict(list)
    for r in scored:
        by[r["category"]].append(r)

    def k(cat):
        return sum(1 for r in by[cat] if r["pass"]), len(by[cat])
    ka, na = k("answerable")
    kn, nn = k("not_in_data")
    kf, nf = k("followup")
    halluc = sum(1 for r in by["not_in_data"] if not r["pass"])
    hits = [r for r in by["answerable"] + by["followup"] if r["retrieval_hit"] != ""]
    hit_k = sum(1 for r in hits if r["retrieval_hit"] is True or r["retrieval_hit"] == "True")
    times = [float(r["seconds"]) for r in results if float(r["seconds"]) > 0]
    tot_k = sum(1 for r in scored if r["pass"])

    lines = [f"## {title}\n"]
    lines.append(md_table(["Metric", "Result"], [
        ["Overall accuracy", pct(tot_k, len(scored))],
        ["Answer accuracy (answerable)", pct(ka, na)],
        ["Refusal accuracy (not in data)", pct(kn, nn)],
        ["Hallucination rate (answered when it should refuse)", pct(halluc, nn)],
        ["Follow-up accuracy", pct(kf, nf)],
        [f"Retrieval hit rate (right fact in top {config.TOP_K})", pct(hit_k, len(hits))],
        ["Latency mean / median / 90th percentile / max (s)",
         f"{statistics.mean(times):.1f} / {statistics.median(times):.1f} / {pctile(times,0.9):.1f} / {max(times):.1f}"
         if times else "n/a"],
    ]))
    # answerable sub-types
    sub = defaultdict(lambda: [0, 0])
    for r in by["answerable"]:
        note = r["notes"].split(";")[0]
        if note.startswith("list of"):
            note = "semester list"
        sub[note][1] += 1
        sub[note][0] += bool(r["pass"])
    lines.append("\n**Answerable questions by type**\n")
    lines.append(md_table(["Type", "Correct"], [[n, f"{a}/{b}"] for n, (a, b) in sorted(sub.items())]))
    fails = [r for r in scored if not r["pass"]]
    if fails:
        lines.append(f"\n**Failures ({len(fails)}), read these and explain them in the report**\n")
        for r in fails[:25]:
            a = r["answer"].replace("\n", " ")[:140]
            lines.append(f"- #{r['id']} [{r['category']}] {r['question']}  ->  {a}")
    if wall_s:
        lines.append(f"\nWhole run took {wall_s/60:.1f} minutes. Rows with needs_review = yes in the CSV "
                     "should be checked by hand before you quote these numbers.")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------- baseline
BASELINE_SYSTEM = ("You are Sai Assist, the campus assistant of Sai University. "
                   "Answer the user's question in at most three sentences.")


def run_baseline(split):
    """Same questions, plain Llama with NO retrieved facts (shows what RAG adds)."""
    rows = load_rows(split)
    histories, results, t_start = {}, [], time.time()
    for n, row in enumerate(rows, 1):
        key = row["session"] or f"solo_{row['id']}"
        hist = histories.setdefault(key, [])
        hist.append({"role": "user", "content": row["question"]})
        t0 = time.time()
        try:
            ans = llm.chat([{"role": "system", "content": BASELINE_SYSTEM}] + hist[-8:])
        except Exception as e:
            ans = f"ERROR: {e}"
        dt = round(time.time() - t0, 2)
        hist.append({"role": "assistant", "content": ans})
        out = {"answer": ans, "refused": looks_like_refusal(ans), "standalone_question": "",
               "debug_facts": [], "timing": {"total_s": dt}}
        res = score_row(row, out)
        res["retrieval_hit"] = ""
        if row["category"] == "not_in_data":
            res["refusal_by"] = "phrase" if res["refused"] else ""
        results.append(res)
        tag_s = "     " if row["category"] == "context" else ("PASS " if res["pass"] else "FAIL ")
        print(f"[{n}/{len(rows)}] {tag_s}({dt}s) {row['question']}")
    write_csv(OUTDIR / f"baseline_{split}_results.csv", results)
    text = summarise(results, f"Baseline: plain Llama without retrieval (split={split})", time.time() - t_start)
    (OUTDIR / f"baseline_{split}_summary.md").write_text(text, encoding="utf-8")
    print("\n" + text)
    return results, text


# --------------------------------------------------------------------- all in one
def run_all(split):
    parts = ["# Sai Assist: evaluation report\n",
             f"Split: **{split}**. Models: chat `{config.CHAT_MODEL}`, embeddings `{config.EMBED_MODEL}`. "
             f"Settings: top-k {config.TOP_K}, distance threshold {config.RELEVANCE_MAX_DISTANCE}, "
             f"temperature {config.TEMPERATURE}.\n"]
    parts.append(run_retrieval(split))
    r_full, t_full = run_full(split, "full")
    r_base, t_base = run_baseline(split)
    parts += [t_full, t_base]
    (OUTDIR / "REPORT.md").write_text("\n".join(parts), encoding="utf-8")
    print(f"\nCombined report: {OUTDIR / 'REPORT.md'}")


def main():
    ap = argparse.ArgumentParser(description="Sai Assist evaluation")
    ap.add_argument("command", choices=["retrieval", "full", "baseline", "all"])
    ap.add_argument("--split", choices=["dev", "test", "all"], default="test")
    ap.add_argument("--tag", default="full")
    ap.add_argument("--no-direct", action="store_true")
    ap.add_argument("--no-rewrite", action="store_true")
    a = ap.parse_args()
    if a.command == "retrieval":
        run_retrieval(a.split)
    elif a.command == "full":
        run_full(a.split, a.tag, a.no_direct, a.no_rewrite)
    elif a.command == "baseline":
        run_baseline(a.split)
    else:
        run_all(a.split)


if __name__ == "__main__":
    main()
