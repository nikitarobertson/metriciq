"""
main.py — FastAPI app
Exposes the MetricIQ query endpoint consumed by the Slack handler.

Run with:
    uvicorn api.main:app --reload --port 8000
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List, Optional

from rag.retriever import MetricIQRetriever
from llm.answer import generate_answer

app = FastAPI(title="MetricIQ API", version="1.0.0")
retriever = MetricIQRetriever()


class QueryRequest(BaseModel):
    question: str
    top_k: Optional[int] = 5


class SourceItem(BaseModel):
    source: str
    doc_type: str
    similarity: float
    confidence: str


class QueryResponse(BaseModel):
    question: str
    answer: str
    sources: List[str]
    confidence: str
    chunks_used: int


@app.get("/health")
def health():
    return {"status": "ok", "docs_indexed": retriever.collection.count()}


@app.post("/query", response_model=QueryResponse)
def query(req: QueryRequest):
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    chunks = retriever.retrieve(req.question, k=req.top_k)
    result = generate_answer(req.question, chunks)

    return QueryResponse(
        question=req.question,
        answer=result["answer_text"],
        sources=result["sources"],
        confidence=result["confidence"],
        chunks_used=len(chunks),
    )


@app.get("/metrics")
def list_metrics():
    """List all indexed metric names — useful for debugging."""
    results = retriever.collection.get(where={"doc_type": "metric_catalog"})
    return {"count": len(results["ids"]), "metric_ids": results["ids"]}
