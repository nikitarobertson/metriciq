"""
answer.py
Passes retrieved context to Claude and returns a structured MetricIQ answer.
"""

import anthropic
import os
from typing import List, Dict
from dotenv import load_dotenv

load_dotenv()

client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
MODEL  = "claude-opus-4-8"

SYSTEM_PROMPT = """You are MetricIQ, the analytics assistant for NovaFin.
You answer questions about metrics, KPIs, data tables, and SQL using ONLY the provided context.

Rules:
1. Answer directly and clearly — be concise but complete
2. Always cite your sources by name
3. Include a Confidence level: High, Medium, or Low
4. If the context is insufficient, say so honestly — never guess or fabricate numbers
5. When relevant, suggest the most useful table or SQL example
6. Use plain language — assume a business stakeholder, not a data engineer
7. Format your response exactly as shown below

Response format:
{your answer here — 2-4 sentences max}

Sources:
• {source 1}
• {source 2}

Confidence: {High | Medium | Low}
{If relevant: Suggested table/SQL: table_name or SQL example name}
{If Low confidence: ⚠️ I don't have enough context to answer this reliably — please check with the analytics team or browse the metric catalog directly.}"""


def format_context(chunks: List[Dict]) -> str:
    parts = []
    for i, chunk in enumerate(chunks, 1):
        parts.append(
            f"[Source {i}: {chunk['source']} | Type: {chunk['doc_type']} | Similarity: {chunk['similarity']}]\n"
            f"{chunk['content']}\n"
        )
    return "\n---\n".join(parts)


def generate_answer(query: str, chunks: List[Dict]) -> Dict:
    """
    Send the query + retrieved context to Claude and return a structured response.
    Returns: { answer_text, sources, confidence, raw_response }
    """
    if not chunks:
        return {
            "answer_text": "⚠️ I couldn't find relevant context for that question. Please check the metric catalog or ask the analytics team.",
            "sources": [],
            "confidence": "Low",
            "raw_response": "",
        }

    context = format_context(chunks)
    overall_confidence = chunks[0]["confidence"] if chunks else "Low"

    message = client.messages.create(
        model=MODEL,
        max_tokens=600,
        system=SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": f"Question: {query}\n\nRetrieved context:\n{context}",
            }
        ],
    )

    raw = message.content[0].text
    sources = [c["source"] for c in chunks[:3]]  # top 3 sources

    return {
        "answer_text": raw,
        "sources": sources,
        "confidence": overall_confidence,
        "raw_response": raw,
    }
