"""
run_ingest.py
Generates catalog docs from CSVs and loads them into ChromaDB.
Run this once to build the index, then re-run whenever data changes.

Usage:
    python ingest/run_ingest.py
"""

import sys
import os
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent.parent))

from ingest.build_catalog import build_all_docs
import chromadb
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

CHROMA_PATH = os.getenv("CHROMA_DB_PATH", "./chroma_db")
COLLECTION  = "metriciq"


def run():
    print("Building catalog from CSVs...")
    docs = build_all_docs()
    print(f"  {len(docs)} documents generated")

    print(f"\nConnecting to ChromaDB at {CHROMA_PATH}...")
    client = chromadb.PersistentClient(path=CHROMA_PATH)

    # Drop and recreate so re-runs are idempotent
    try:
        client.delete_collection(COLLECTION)
        print("  Cleared existing collection")
    except Exception:
        pass

    collection = client.create_collection(
        name=COLLECTION,
        metadata={"hnsw:space": "cosine"},
    )

    print("\nEmbedding and indexing documents...")
    ids       = [d["id"]       for d in docs]
    contents  = [d["content"]  for d in docs]
    metadatas = [{"doc_type": d["doc_type"], "source": d["source"]} for d in docs]

    # ChromaDB uses its built-in sentence-transformer embeddings by default
    collection.add(ids=ids, documents=contents, metadatas=metadatas)

    print(f"\n✓ Indexed {collection.count()} documents into ChromaDB")
    print(f"  Location: {Path(CHROMA_PATH).resolve()}")
    print("\nReady. Run `python test_query.py` to verify retrieval.")


if __name__ == "__main__":
    run()
