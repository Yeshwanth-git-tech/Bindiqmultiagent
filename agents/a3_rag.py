"""
Agent 3 — RAG (FOCUS AGENT).

The knowledge graph (Agent 2) tells us WHICH carriers are eligible. RAG tells us
the DETAILS the graph doesn't encode: pricing formulas, coverage caveats, binding
authority rules, and multi-carrier placement guidance — all of which live in
free-text policy documents.

The query is constructed from the submission plus the eligible carriers, so
retrieval is targeted rather than generic. Retrieved passages flow into state for
Agent 4's decision, and a short synthesis is written for the audit trail.
"""
from __future__ import annotations

from state import BindIQState
from rag.retriever import get_retriever
from utils.llm import complete

_retriever = None


def _get():
    global _retriever
    if _retriever is None:
        _retriever = get_retriever()
    return _retriever


def run(state: BindIQState) -> BindIQState:
    sub = state["submission"]
    eligibility = state.get("eligibility", {})
    trace = state.get("trace", [])

    eligible = [c for c, e in eligibility.items() if e["eligible"]]
    coverages = " ".join(sub.get("coverage_requested", []))
    biz = sub.get("business_type", "")

    # Targeted query: business class + coverages + eligible carrier names +
    # the two topics we always need from the corpus (pricing, binding authority).
    query = (
        f"{biz} {coverages} appetite pricing rate binding authority "
        + " ".join(eligible)
    )
    passages = _get().retrieve(query, k=5)

    # Also pull binding-rule context explicitly so the decision agent always sees it.
    binding = _get().retrieve("binding authority automatically bind referral", k=2)
    seen = {p["text"] for p in passages}
    for p in binding:
        if p["text"] not in seen:
            passages.append(p)

    context_block = "\n\n".join(
        f"[{p['source']}] {p['text']}" for p in passages)
    summary = complete(
        "Summarize the carrier appetite and pricing rules relevant to this "
        f"submission in 2 sentences.\n\nContext:\n{context_block}",
        system="You are an underwriting assistant. Be concise and factual.",
    )

    trace.append(
        f"[A3 rag] retrieved {len(passages)} passages "
        f"from {len({p['source'] for p in passages})} policy docs "
        f"(targeting: {', '.join(eligible) or 'all carriers'})"
    )

    return {
        **state,
        "retrieved_context": passages,
        "rag_summary": summary.strip(),
        "trace": trace,
    }
