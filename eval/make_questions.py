"""Builds eval/questions.csv (100 scored questions) from data/exams.json.

    python -m eval.make_questions

The expected answers are taken from the exam records themselves (dates and subject codes),
so they are only as correct as exams.json. BEFORE you quote final numbers, spot-check 15-20
rows of questions.csv against the official PDF (column `expected` vs the PDF). Re-running this
script overwrites questions.csv, so do your manual edits after the last run.

CSV columns
  id        running number
  session   questions with the same session are asked in order in one conversation
  category  answerable | not_in_data | followup | context   (context = setup turn of a
            follow-up pair; it is asked but NOT scored)
  split     dev (30 scored questions, use these while tuning) | test (70, run once at the end)
  question  what the user types
  expected  all of these must appear in the answer (separate with |; use / for alternatives,
            e.g. "7 December/December 7"). Empty for not_in_data.
  gold_ids  record id(s) that should be among the retrieved facts (separate with |)
  notes     free text
"""
import csv
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = 301                      # fixed so everybody gets the same file
OUT = ROOT / "eval" / "questions.csv"

records = json.load(open(ROOT / "data" / "exams.json", encoding="utf-8"))
by_id = {r["id"]: r for r in records}
SUB = [r for r in records if r["id"].startswith("exam_sub_")]
SEM = [r for r in records if r["id"].startswith("exam_sem_")]
DAY = [r for r in records if r["id"].startswith("exam_day_")]
rng = random.Random(SEED)


# ---------------------------------------------------------------- parsing helpers
def sub_info(r):
    m = re.search(r"exam for (.+?) \(([^)]+)\) is on \w+, (\d+) (\w+) 2026", r["text"])
    name, code, d, mon = m.groups()
    return {"id": r["id"], "name": name, "code": code, "date": f"{d} {mon}",
            "alt": f"{mon} {d}", "text": r["text"]}


def codes_in(text):
    """subject codes in brackets; for 'A / B' double codes keep the first one"""
    found = re.findall(r"\(([^)]+)\)", text)
    return [c.split(" / ")[0].strip() for c in found if re.search(r"\d", c)]


def date_exp(s):
    d, mon = s["date"].split()
    return f"{d} {mon}/{mon} {d}/{d}th {mon}"


subs = [sub_info(r) for r in SUB]
# subjects whose NAME is unique (so "when is X exam" has one clear answer)
names = [s["name"] for s in subs]
uniq = [s for s in subs if names.count(s["name"]) == 1 and "/" not in s["code"]]
rng.shuffle(uniq)


def sem_label(r):
    m = re.match(r"(\w+) Semester (\d+)", r["text"])
    return m.group(1), int(m.group(2))


def day_segments(r):
    """{'SCDS': 'Semester 1: Programming in C (CS101), ...'} for one exam_day record"""
    head, _, body = r["text"].partition(": ")
    date = re.search(r"(\d+) (\w+) 2026", head)
    segs = {}
    for part in body.rstrip(".").split("; "):
        sch, _, rest = part.partition(" - ")
        segs[sch.strip()] = rest
    return f"{date.group(1)} {date.group(2)}", segs


rows = []          # dicts without id/split yet


def add(session, category, question, expected="", gold="", notes=""):
    rows.append({"session": session, "category": category, "question": question,
                 "expected": expected, "gold_ids": gold, "notes": notes})


# ================================================================ ANSWERABLE (60)
# --- 12 subject date by plain name
for s in uniq[:12]:
    add("", "answerable", f"When is the {s['name']} exam?", date_exp(s), s["id"], "subject by name")
# --- 6 subject date by code
for s in uniq[12:18]:
    add("", "answerable", f"exam date for {s['code']}", date_exp(s), s["id"], "subject by code")
# --- 6 subject date with school + semester
for s in uniq[18:24]:
    sch_sem = re.search(r"It is for: (\w+) Semester (\d+)", s["text"])
    sch, sem = sch_sem.groups()
    add("", "answerable", f"When is {s['name']} for {sch} semester {sem}?", date_exp(s), s["id"],
        "subject with school+sem")
# --- 8 casual / typo style
for s, tpl in zip(uniq[24:32], [
        "{n} exam date??", "whens {n} exam", "pls tell {n} exam day", "{n} paper kab hai in december",
        "date of {n} end sem", "do you know the date of the {n} exam", "{c} exam when", "{n} exm date"]):
    add("", "answerable", tpl.format(n=s["name"].lower(), c=s["code"].lower()), date_exp(s), s["id"], "casual wording")
# --- 16 semester lists
sem_pool = SEM[:]
rng.shuffle(sem_pool)
ordinal = {1: "1st", 3: "3rd", 5: "5th", 7: "7th", 9: "9th"}
yearword = {1: "first", 3: "second", 5: "third", 7: "fourth", 9: "fifth"}
for i, r in enumerate(sem_pool[:16]):
    sch, sem = sem_label(r)
    codes = codes_in(r["text"])
    if i < 8:
        q = f"What are the exam dates for {sch} semester {sem}?"
    elif i < 12:
        q = f"{sch} {yearword[sem]} year exam timetable"
    else:
        q = f"give me {ordinal[sem]} sem {sch} exam details"
    add("", "answerable", q, "|".join(dict.fromkeys(codes)), r["id"], f"list of {len(codes)} subjects")
# --- 8 exams on a day, for one school
cands = []
for r in DAY:
    date, segs = day_segments(r)
    for sch, rest in segs.items():
        cs = codes_in(rest)
        if 1 <= len(cs) <= 4:
            cands.append((r["id"], date, sch, cs))
rng.shuffle(cands)
used_days = set()
picked = []
for c in cands:
    if c[0] in used_days and len(picked) < 6:
        continue
    used_days.add(c[0])
    picked.append(c)
    if len(picked) == 8:
        break
for rid, date, sch, cs in picked:
    add("", "answerable", f"Which {sch} exams are on {date}?", "|".join(dict.fromkeys(cs)), rid, "school on one day")
# --- 4 general
gen = by_id["exam_gen_001"]
add("", "answerable", "When do the end semester exams start?", "7 December/December 7", gen["id"], "general")
add("", "answerable", "When is the last day of the end semester exams?", "18 December/December 18", gen["id"], "general")
add("", "answerable", "What time do the exams begin?", "10:00", gen["id"], "general")
add("", "answerable", "Is there any exam on Sunday 13 December?", "no", gen["id"], "general; answer is that there is none")

assert sum(r["category"] == "answerable" for r in rows) == 60, sum(r["category"] == "answerable" for r in rows)

# ================================================================ NOT IN DATA (25)
NOT_IN = [
    ("What is the cafeteria menu for Monday?", ""),
    ("What is the Wi-Fi password of the girls hostel?", ""),
    ("Who is the principal's personal driver?", ""),
    ("Who won the cricket match yesterday?", ""),
    ("What is the capital of France?", "general knowledge"),
    ("How do I cook biryani?", "general knowledge"),
    ("What is the placement package at Sai University?", ""),
    ("What is the weather in Chennai today?", ""),
    ("Can you write me a poem about rain?", "general knowledge"),
    ("Who is the vice chancellor's spouse?", ""),
    ("What are the results of the December exams?", "related to exam data but not in it"),
    ("When is the supplementary exam for SCDS?", "related but not in data"),
    ("Where can I find the question paper of CS101?", "related but not in data"),
    ("When will the revaluation results be announced?", "related but not in data"),
    ("What is the pass mark for the end semester exams?", "related but not in data"),
    ("Which professor will teach Machine Learning next semester?", ""),
    ("When is the exam for the Pharmacy school?", "school does not exist"),
    ("What is the stock price of Tesla?", "general knowledge"),
    ("Tell me a joke", "general knowledge"),
    ("How many students study at Sai University?", ""),
    ("Does the university have a swimming pool?", ""),
    ("Who is the football coach?", ""),
    ("What is the dress code for the convocation?", ""),
    ("When is the exam for SCDS semester 2?", "tricky: even semester, only odd semesters are in the timetable"),
    ("What is the exam timetable for SCDS 9th semester?", "tricky: SCDS has no semester 9 exams in the data"),
]
for q, note in NOT_IN:
    add("", "not_in_data", q, "", "", note)
assert len(NOT_IN) == 25

# ================================================================ FOLLOW-UPS (15 pairs)
# 5 subject -> subject
for k, (a, b) in enumerate(zip(uniq[32:37], uniq[37:42])):
    add(f"f{k+1}", "context", f"When is the {a['name']} exam?", date_exp(a), a["id"], "setup turn")
    add(f"f{k+1}", "followup", f"And {b['name']}?", date_exp(b), b["id"], "subject -> subject")
# 4 semester -> semester (same school)
by_school = {}
for r in SEM:
    sch, sem = sem_label(r)
    by_school.setdefault(sch, {})[sem] = r
pairs = [("SCDS", 5, 3), ("SOL", 3, 5), ("SAS", 1, 3), ("SCDS", 1, 7)]
for k, (sch, s1, s2) in enumerate(pairs, start=6):
    r1, r2 = by_school[sch][s1], by_school[sch][s2]
    add(f"f{k}", "context", f"What are the exam dates for {sch} semester {s1}?", "|".join(dict.fromkeys(codes_in(r1["text"]))), r1["id"], "setup turn")
    add(f"f{k}", "followup", f"And for semester {s2}?", "|".join(dict.fromkeys(codes_in(r2["text"]))), r2["id"], "semester -> semester")
# 3 school -> school (same semester)
pairs = [(3, "SCDS", "SOL"), (1, "SOL", "SAS"), (3, "SAS", "SOT")]
for k, (sem, sa, sb) in enumerate(pairs, start=10):
    ra, rb = by_school[sa][sem], by_school[sb][sem]
    add(f"f{k}", "context", f"What are the exam dates for {sa} semester {sem}?", "|".join(dict.fromkeys(codes_in(ra["text"]))), ra["id"], "setup turn")
    add(f"f{k}", "followup", f"What about {sb}?", "|".join(dict.fromkeys(codes_in(rb["text"]))), rb["id"], "school -> school")
# 3 day -> day (same school, school must appear on both days)
day_by_school = {}
for r in DAY:
    date, segs = day_segments(r)
    for sch, rest in segs.items():
        cs = codes_in(rest)
        if 1 <= len(cs) <= 4:
            day_by_school.setdefault(sch, []).append((r["id"], date, cs))
made = 0
for sch in ["SCDS", "SOL", "SAS", "SOT", "SOB", "SOAI"]:
    lst = day_by_school.get(sch, [])
    if len(lst) >= 2 and made < 3:
        (id1, d1, c1), (id2, d2, c2) = lst[0], lst[1]
        k = 13 + made
        add(f"f{k}", "context", f"Which {sch} exams are on {d1}?", "|".join(dict.fromkeys(c1)), id1, "setup turn")
        add(f"f{k}", "followup", f"And on {d2}?", "|".join(dict.fromkeys(c2)), id2, "day -> day")
        made += 1
assert made == 3, made
assert sum(r["category"] == "followup" for r in rows) == 15

# ================================================================ split + write
# dev = 30 scored questions (18 answerable, 7 not_in_data, 5 followup), test = 70 (42 / 18 / 10)
DEV = {"answerable": 18, "not_in_data": 7, "followup": 5}
for cat, n_dev in DEV.items():
    groups = []
    for r in rows:
        if r["category"] == cat:
            groups.append(r)
    idx = list(range(len(groups)))
    rng.shuffle(idx)
    dev_idx = set(idx[:n_dev])
    for i, g in enumerate(groups):
        g["split"] = "dev" if i in dev_idx else "test"
# a context row belongs to the split of its follow-up
split_of_session = {r["session"]: r["split"] for r in rows if r["category"] == "followup"}
for r in rows:
    if r["category"] == "context":
        r["split"] = split_of_session[r["session"]]

# put each conversation together, keep the rest in order
ordered = [r for r in rows if not r["session"]] + [r for r in rows if r["session"]]
for n, r in enumerate(ordered, 1):
    r["id"] = n
cols = ["id", "session", "category", "split", "question", "expected", "gold_ids", "notes"]
with open(OUT, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=cols)
    w.writeheader()
    w.writerows(ordered)

from collections import Counter
print(f"wrote {OUT} ({len(ordered)} rows)")
print(Counter((r["category"], r["split"]) for r in ordered))
