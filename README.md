# Sai Assist: starter project

Ask a question -> find verified facts in `data/` -> Llama 3.1 8B (Ollama) answers from those facts only.
If nothing relevant is found, it says "I don't have that information" and the LLM is never called.

## Run it (Windows PowerShell)

```
cd sai-assist
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python ingest.py                      # embeds data/*.json into ChromaDB (re-run after every data change)
uvicorn app.main:app --reload         # start the server
```
Open http://127.0.0.1:8000 . Check http://127.0.0.1:8000/health first, it should show the record count.

Ollama must be running (the llama icon in the system tray) with `llama3.1:8b` and `nomic-embed-text` pulled.

## IMPORTANT: the sample data is fake
Every record in `data/` with source "SAMPLE - REPLACE WITH REAL DATA" is a placeholder.
Replace them with real, verified facts. Keep the same format:

```json
{
  "id": "fac_001",                 // unique across ALL files
  "type": "location",
  "text": "One plain sentence with the fact.",
  "keywords": ["dean", "dean cabin"],   // alternate words people use, incl. Tamil words in English letters
  "source": "official website / Registrar office",
  "audience": "student",           // optional: all (default) / student / faculty / parent / visitor
  "department": "CSE",             // optional: all (default) or a department name
  "year": "1"                      // optional: all (default) or 1-4
}
```
Facts that differ by department/year (like exam dates) need separate records with `department`/`year` set,
so a first-year CSE student gets the first-year CSE date.

Tips for good data: one fact per record; put the answer in the sentence (room number, date, amount);
write names the way students say them; one record per person, not one big list.

## Tuning (all in app/config.py)
- `CHAT_MODEL`: switch to `llama3.2:3b` if answers feel slow.
- `RELEVANCE_MAX_DISTANCE`: refusal strictness. It refuses valid questions? Raise it (0.55 -> 0.65).
  It answers things that aren't in the data? Lower it (0.55 -> 0.45). Use /chat's `debug_facts`
  (visible in the browser's Network tab) to see the distances, then tune with the eval set.

## Evaluate
Fill `eval/questions.csv` (answerable / not_in_data / followup), then:
```
python -m eval.run_eval
```
It prints accuracy per category and response times, and writes `eval/results.csv`.
After changing data, run `python ingest.py` again.

## Files
- `ingest.py` data -> embeddings -> ChromaDB
- `app/rag.py` retrieval, profile filtering, refusal, prompt, follow-up rewriting
- `app/llm.py` the only file that calls Ollama
- `app/db.py` SQLite chat history
- `app/main.py` API routes (`/chat`, `/history`, `/clear`, `/health`, `/reload`)
- `static/index.html` chat page
