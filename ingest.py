"""Reads every data/*.json file, embeds each record, stores it in ChromaDB.

Run this ONCE at the start, and again every time you change anything in data/.
    python ingest.py
"""
import json
import sys

import chromadb

from app import config, llm


def load_records():
    records = []
    for path in sorted(config.DATA_DIR.glob("*.json")):
        with open(path, encoding="utf-8") as f:
            items = json.load(f)
        for item in items:
            for field in ("id", "text"):
                if field not in item:
                    sys.exit(f"{path.name}: a record is missing '{field}': {item}")
            item.setdefault("type", path.stem)
            item.setdefault("keywords", [])
            item.setdefault("audience", "all")      # all / student / faculty / visitor
            item.setdefault("department", "all")    # e.g. CSE / all
            item.setdefault("year", "all")          # e.g. 1 / all
            item.setdefault("source", "")
            item["_file"] = path.name
            records.append(item)
    return records


def main():
    records = load_records()
    ids = [r["id"] for r in records]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        sys.exit(f"Duplicate ids found (every id must be unique): {sorted(dupes)}")

    print(f"Loaded {len(records)} records from {config.DATA_DIR}")

    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    try:
        client.delete_collection(config.COLLECTION)
    except Exception:
        pass
    col = client.create_collection(config.COLLECTION, metadata={"hnsw:space": "cosine"})

    for i, r in enumerate(records, 1):
        # Embed text + keywords together so alternate phrasings ("dean cabin") match.
        to_embed = r["text"] + " " + " ".join(r["keywords"])
        col.add(
            ids=[r["id"]],
            embeddings=[llm.embed(to_embed, kind="document")],
            documents=[r["text"]],
            metadatas=[{
                "type": r["type"],
                "keywords": "|".join(k.lower() for k in r["keywords"]),
                "audience": r["audience"],
                "department": r["department"],
                "year": str(r["year"]),
                "source": r["source"],
                "file": r["_file"],
            }],
        )
        if i % 10 == 0 or i == len(records):
            print(f"  embedded {i}/{len(records)}")

    print("Done. ChromaDB is ready.")


if __name__ == "__main__":
    main()
