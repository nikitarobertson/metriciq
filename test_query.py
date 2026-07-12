"""
test_query.py
Verify the retriever and Claude answer engine are working before wiring up Slack.

Usage:
    python test_query.py
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from rag.retriever import MetricIQRetriever
from llm.answer import generate_answer

TEST_QUESTIONS = [
    "What does activation rate mean?",
    "Why is MRR down?",
    "Which table has retention data?",
    "What is the SQL for premium adoption?",
    "How is Revenue Per Subscriber calculated?",
]


def main():
    print("Connecting to ChromaDB...")
    retriever = MetricIQRetriever()
    print(f"  {retriever.collection.count()} documents indexed\n")

    for question in TEST_QUESTIONS:
        print(f"Q: {question}")
        print("-" * 60)

        chunks = retriever.retrieve(question, k=4)
        print(f"Retrieved {len(chunks)} chunks:")
        for c in chunks:
            print(f"  [{c['confidence']}] {c['source']} (similarity: {c['similarity']})")

        print("\nGenerating answer with Claude...")
        result = generate_answer(question, chunks)
        print(f"\nAnswer:\n{result['answer_text']}")
        print(f"\nConfidence: {result['confidence']}")
        print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
