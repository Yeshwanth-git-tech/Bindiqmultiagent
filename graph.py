"""
BindIQ pipeline graph.

Wires the six agents into a single LangGraph StateGraph. Every node receives the
shared BindIQState, mutates its slice, and returns it — LangGraph threads that one
object through the whole pipeline, which is the "shared memory space" the agents
communicate through. No external message bus, no per-agent state.

Flow:
    intake -> knowledge_graph -> rag -> decision -> [decline?] -> notify
                                                  else -> portal -> notify

If LangGraph isn't installed, a tiny sequential executor with the same semantics
runs instead, so the pipeline works anywhere.
"""
from __future__ import annotations

from state import BindIQState
from agents import a1_intake, a2_knowledge_graph, a3_rag, a4_decision, a5_portal, a6_notify


def _route_after_decision(state: BindIQState) -> str:
    return "notify" if state.get("declined") else "portal"


def build_graph():
    """Return a compiled LangGraph app, or a fallback runner with .invoke()."""
    try:
        from langgraph.graph import StateGraph, END
    except ImportError:
        return _FallbackApp()

    g = StateGraph(BindIQState)
    g.add_node("intake", a1_intake.run)
    g.add_node("knowledge_graph", a2_knowledge_graph.run)
    g.add_node("rag", a3_rag.run)
    g.add_node("decision", a4_decision.run)
    g.add_node("portal", a5_portal.run)
    # g.add_node("notify", a6_notify.run)   # Agent 6 (quote-to-bind email) disabled for demo

    g.set_entry_point("intake")
    g.add_edge("intake", "knowledge_graph")
    g.add_edge("knowledge_graph", "rag")
    g.add_edge("rag", "decision")
    g.add_conditional_edges("decision", _route_after_decision,
                            {"portal": "portal", "notify": END})
    g.add_edge("portal", END)
    # g.add_edge("notify", END)
    return g.compile()


class _FallbackApp:
    """Same execution semantics as the LangGraph app, dependency-free."""

    def invoke(self, state: BindIQState) -> BindIQState:
        state = a1_intake.run(state)
        state = a2_knowledge_graph.run(state)
        state = a3_rag.run(state)
        state = a4_decision.run(state)
        if not state.get("declined"):
            state = a5_portal.run(state)
        # state = a6_notify.run(state)   # Agent 6 disabled for demo
        return state
