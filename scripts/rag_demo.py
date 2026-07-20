"""
Demo the RAG agent's retrieval in isolation — good for a screenshot showing the
LlamaIndex Cloud vector search returning ranked policy passages.

Run:
    python scripts/rag_demo.py
    python scripts/rag_demo.py "dental professional liability pricing"

Uses whatever retriever get_retriever() selects: LlamaCloud if configured,
else local LlamaIndex, else BM25.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from rag.retriever import get_retriever

DEFAULT_QUERIES = [
    "restaurant general liability pricing and appetite",
    "contractor workers compensation rate per employee",
    "dental office professional liability which carrier",
    "when can a submission be automatically bound",
]


def main():
    retriever = get_retriever()
    print(f"Retriever: {type(retriever).__name__}\n")

    queries = sys.argv[1:] or DEFAULT_QUERIES
    for q in queries:
        print("=" * 72)
        print(f"QUERY: {q}")
        print("-" * 72)
        for i, p in enumerate(retriever.retrieve(q, k=3), 1):
            snippet = p["text"][:200].replace("\n", " ")
            print(f"  [{i}] score={p['score']:<7} source={p['source']}")
            print(f"      {snippet}...")
        print()


if __name__ == "__main__":
    main()
