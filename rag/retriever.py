"""
retriever.py
Handles semantic search against the ChromaDB metric knowledge base.
"""

import chromadb
import os
from typing import List, Dict
from dotenv import load_dotenv

load_dotenv()

CHROMA_PATH = os.getenv("CHROMA_DB_PATH", "./chroma_db")
COLLECTION  = "metriciq"
TOP_K       = 5


class MetricIQRetriever:
    def __init__(self):
        self.client = chromadb.PersistentClient(path=CHROMA_PATH)
        self.collection = self.client.get_collection(COLLECTION)

    def retrieve(self, query: str, k: int = TOP_K) -> List[Dict]:
        """
        Semantic search against the knowledge base.
        Returns ranked chunks with source metadata and confidence labels.
        """
        results = self.collection.query(
            query_texts=[query],
            n_results=min(k, self.collection.count()),
            include=["documents", "metadatas", "distances"],
        )

        chunks = []
        docs      = results["documents"][0]
        metadatas = results["metadatas"][0]
        distances = results["distances"][0]

        for doc, meta, dist in zip(docs, metadatas, distances):
            # ChromaDB cosine distance: 0 = identical, 2 = opposite
            # Convert to a 0-1 similarity score
            similarity = 1 - (dist / 2)

            confidence = (
                "High"   if similarity >= 0.75 else
                "Medium" if similarity >= 0.55 else
                "Low"
            )

            chunks.append({
                "content":    doc,
                "source":     meta.get("source", "Unknown"),
                "doc_type":   meta.get("doc_type", "unknown"),
                "similarity": round(similarity, 3),
                "confidence": confidence,
            })

        return chunks

    def retrieve_by_type(self, query: str, doc_type: str, k: int = 3) -> List[Dict]:
        """Retrieve only from a specific doc type (metric_catalog, table_docs, sql_example, metric_tree)."""
        results = self.collection.query(
            query_texts=[query],
            n_results=min(k, self.collection.count()),
            where={"doc_type": doc_type},
            include=["documents", "metadatas", "distances"],
        )

        chunks = []
        for doc, meta, dist in zip(
            results["documents"][0],
            results["metadatas"][0],
            results["distances"][0],
        ):
            similarity = 1 - (dist / 2)
            chunks.append({
                "content":    doc,
                "source":     meta.get("source", "Unknown"),
                "doc_type":   doc_type,
                "similarity": round(similarity, 3),
                "confidence": "High" if similarity >= 0.75 else "Medium" if similarity >= 0.55 else "Low",
            })

        return chunks
