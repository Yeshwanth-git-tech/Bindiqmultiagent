"""
RAG retrieval over the carrier policy / appetite corpus.

Two interchangeable retrievers behind one interface:
  * LlamaIndexRetriever — VectorStoreIndex + embeddings (production BindIQ path).
    Activated when USE_LLAMAINDEX=1 and the embedding deps are installed.
  * BM25Retriever       — rank_bm25 lexical retrieval, zero heavy deps. Default.

BindIQ's production retrieval is hybrid (dense vectors + BM25). BM25 alone is the
lexical half and is a legitimate standalone retriever for this corpus, which is
keyword-dense (carrier names, NAICS prefixes, coverage terms). The interface is
identical so the graph node never changes.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from rank_bm25 import BM25Okapi

POLICY_DIR = Path(__file__).resolve().parent.parent / "data" / "policies"


def _chunk(text: str, source: str, size: int = 60) -> list[dict]:
    """Paragraph-aware chunking; falls back to word windows for long paragraphs."""
    chunks = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        words = para.split()
        if len(words) <= size:
            chunks.append({"text": para, "source": source})
        else:
            for i in range(0, len(words), size):
                chunks.append({"text": " ".join(words[i:i + size]), "source": source})
    return chunks


def _load_corpus() -> list[dict]:
    docs = []
    for path in sorted(POLICY_DIR.glob("*.txt")):
        docs.extend(_chunk(path.read_text(), path.name))
    return docs


class BM25Retriever:
    def __init__(self) -> None:
        self.docs = _load_corpus()
        self.tokenized = [self._tok(d["text"]) for d in self.docs]
        self.bm25 = BM25Okapi(self.tokenized)

    @staticmethod
    def _tok(s: str) -> list[str]:
        return re.findall(r"[a-z0-9]+", s.lower())

    def retrieve(self, query: str, k: int = 4) -> list[dict[str, Any]]:
        scores = self.bm25.get_scores(self._tok(query))
        ranked = sorted(zip(self.docs, scores), key=lambda x: x[1], reverse=True)
        out = []
        for doc, score in ranked[:k]:
            if score <= 0:
                continue
            out.append({"text": doc["text"], "source": doc["source"],
                        "score": round(float(score), 3)})
        return out


class LlamaIndexRetriever:
    """Production path: local VectorStoreIndex + HuggingFace embeddings."""

    def __init__(self) -> None:
        from llama_index.core import Document, VectorStoreIndex, Settings
        from llama_index.embeddings.huggingface import HuggingFaceEmbedding
        Settings.embed_model = HuggingFaceEmbedding(
            model_name="BAAI/bge-small-en-v1.5")
        Settings.llm = None
        docs = [Document(text=d["text"], metadata={"source": d["source"]})
                for d in _load_corpus()]
        self.index = VectorStoreIndex.from_documents(docs)

    def retrieve(self, query: str, k: int = 4) -> list[dict[str, Any]]:
        nodes = self.index.as_retriever(similarity_top_k=k).retrieve(query)
        return [{"text": n.get_content(),
                 "source": n.metadata.get("source", ""),
                 "score": round(float(n.get_score() or 0), 3)} for n in nodes]


class LlamaCloudRetriever:
    """Managed LlamaIndex Cloud index. Requires LLAMA_CLOUD_API_KEY and an index
    named by LLAMA_CLOUD_INDEX (created by scripts/upload_llamacloud.py)."""

    def __init__(self) -> None:
        from llama_cloud_services import LlamaCloudIndex
        self.index = LlamaCloudIndex(
            name=os.environ["LLAMA_CLOUD_INDEX"],
            project_name=os.environ.get("LLAMA_CLOUD_PROJECT", "Default"),
            api_key=os.environ["LLAMA_CLOUD_API_KEY"],
        )

    def retrieve(self, query: str, k: int = 4) -> list[dict[str, Any]]:
        nodes = self.index.as_retriever(similarity_top_k=k).retrieve(query)
        out = []
        for n in nodes:
            out.append({
                "text": n.get_content(),
                "source": n.metadata.get("file_name") or n.metadata.get("source", ""),
                "score": round(float(n.get_score() or 0), 3),
            })
        return out


def get_retriever():
    # 1) LlamaIndex Cloud (managed vector index) if configured
    if os.environ.get("LLAMA_CLOUD_API_KEY") and os.environ.get("LLAMA_CLOUD_INDEX"):
        try:
            return LlamaCloudRetriever()
        except Exception as e:
            import traceback
            print(f"[rag] LlamaCloud unavailable, falling back to BM25.")
            print(f"[rag]   {type(e).__name__}: {e}")
            if os.environ.get("RAG_DEBUG"):
                traceback.print_exc()
    # 2) Local LlamaIndex + HuggingFace embeddings
    if os.environ.get("USE_LLAMAINDEX") == "1":
        try:
            return LlamaIndexRetriever()
        except Exception:
            pass
    # 3) BM25 lexical (zero-dependency default)
    return BM25Retriever()