# How to run the Sai Assist evaluation (step by step)

Do everything in PowerShell, inside the `sai-assist` folder, with the virtual environment
activated and Ollama running. Do NOT run the evaluation while you are also chatting in the
browser (both use Ollama and the timings would be wrong). You can leave uvicorn off.

## 0. One-time setup
1. Copy the whole `eval` folder from this zip into `sai-assist` (replace the old one).
2. Run `python ingest.py` and check it says 144 records.

## 1. Check the questions (30 minutes, do not skip)
`eval/questions.csv` has 115 rows: 100 scored questions plus 15 "context" rows (the first
question of each follow-up pair; they are asked but not scored).
The expected answers were generated from `data/exams.json`, so they are only as correct as
that file. Open the CSV in Excel, pick 15-20 rows (mix of subject dates, semester lists and
day lists) and compare the `expected` column with the official PDF. Tell me if you find a
mistake and I will fix it. Rewording a question is fine; keep the columns as they are.
If you rebuild the file with `python -m eval.make_questions`, it overwrites your edits.

The `split` column: 30 scored questions are `dev` (you may tune on them), 70 are `test`
(final exam: run them once, after you have stopped changing settings).

## 2. Retrieval test (about 2 minutes, no LLM)
    python -m eval.run_eval retrieval --split all
Compares keyword-only, vector-only and hybrid search, and tries thresholds 0.35 to 0.70.
Result is saved in `eval/results/retrieval_all.md`. This gives you the table that justifies
the hybrid search and the 0.55 threshold.

## 3. Tune on the dev questions (about 10 minutes per run)
    python -m eval.run_eval full --split dev
Read the failures list. If something is clearly wrong, change the prompt or settings, run
again. Each run overwrites `full_dev_*`. Stop when you are happy.

## 4. The final run on the test questions (about 20-30 minutes)
Write down your final settings first (they go in the report). Then:
    python -m eval.run_eval full --split test
Do not change anything and re-run to get a better number; report what this run gives.

## 5. The baseline: plain Llama with no facts (about 15 minutes)
    python -m eval.run_eval baseline --split test
This shows what happens without RAG. Expect it to fail almost every exam question and to
invent answers to not-in-data questions. That is your key evidence that RAG is needed.

## 6. Optional extra comparisons (each about 20 minutes)
    python -m eval.run_eval full --split test --no-direct --tag nodirect
Turns off the direct-timetable shortcut, so you see how well the LLM alone copes with long lists.
    python -m eval.run_eval full --split test --no-rewrite --tag norewrite
Turns off follow-up rewriting, so you see why that step exists.
(If your rag.py has no `_direct_timetable`, the first one changes nothing; skip it.)

## 7. Everything in one command (about 40 minutes)
    python -m eval.run_eval all --split test
Runs steps 2, 4 and 5 and writes `eval/results/REPORT.md`.

## 8. Check the answers by hand (30 minutes)
Open `eval/results/full_test_results.csv` in Excel. Filter `needs_review` = yes. For each row
read the answer: if the bot was actually right (worded differently) or wrong, fix the `pass`
column, and count again. Real-world evaluations always have this step. Note how many rows you
changed; mention it in the report.

## What the numbers mean
- Answer accuracy: of the answerable questions, how many the bot got right.
- Refusal accuracy: of the not-in-data questions, how many it correctly refused.
- Hallucination rate: 100% minus refusal accuracy (it answered when it should not).
- Follow-up accuracy: "And for semester 3?" style questions answered correctly.
- Retrieval hit rate: the correct fact was among the 5 facts given to the LLM.
- Latency: seconds per answer on your laptop (state the laptop in the report).
- "95% CI" is the range the true value probably lies in. With 70 questions it is wide, so
  say "about 90%", not "exactly 91.4%".

## Honest notes for the report
- The 15 placeholder facts (faculty, fees, ...) are in the database but not tested here.
- The answerable questions all come from the exam data, because that is the only real data.
- Questions were generated from templates and then reworded a little, so they are cleaner
  than what real students type. Say so, and mention the 8 casual-style questions.
- Tricky not-in-data cases: "SCDS semester 2" and "SCDS 9th semester" (they look like exam
  questions but the data has no such record).

## Files
- `make_questions.py`: builds `questions.csv` from the exam data.
- `run_eval.py`: all commands above.
- `results/`: created when you run things (CSV per question + summaries in Markdown).
