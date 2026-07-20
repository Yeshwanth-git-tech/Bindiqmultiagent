"""
Agent 2 — Knowledge Graph (FOCUS AGENT).

Writes the submission into the ontology-backed graph, then runs graph queries to
determine, per carrier, whether the risk is eligible. This is deterministic,
auditable reasoning — the graph encodes carrier appetite as first-class facts
(HAS_APPETITE / DECLINES / WRITES edges) rather than burying it in prose. The LLM
never decides eligibility here; the graph does. That separation is deliberate:
underwriting eligibility must be explainable and reproducible.

Output written to state['eligibility']:
    {
      carrier: {
        eligible: bool,
        coverages_covered: [...],   # requested coverages this carrier writes
        coverages_gap: [...],       # requested coverages this carrier does NOT write
        reasons: [...],             # human-readable pass/fail explanations
      }, ...
    }
"""
from __future__ import annotations

from state import BindIQState
from kg.graph import get_graph


def run(state: BindIQState) -> BindIQState:
    sub = state["submission"]
    trace = state.get("trace", [])
    g = get_graph()

    try:
        g.write_submission(sub)

        requested = set(sub.get("coverage_requested", []))
        naics = sub.get("naics_code", "")
        revenue = sub.get("annual_revenue", 0) or 0
        claims = sub.get("prior_claims", 0) or 0

        candidates = g.carriers_for(naics)
        eligibility: dict[str, dict] = {}

        for carrier, info in candidates:
            writes = set(info["writes"])
            covered = sorted(requested & writes)
            gap = sorted(requested - writes)
            reasons = []
            ok = True

            if not covered:
                ok = False
                reasons.append("writes none of the requested coverages")
            if info["max_revenue"] is not None and revenue > info["max_revenue"]:
                ok = False
                reasons.append(
                    f"revenue ${revenue:,.0f} exceeds appetite cap "
                    f"${info['max_revenue']:,.0f}")
            if info["max_claims"] is not None and claims > info["max_claims"]:
                ok = False
                reasons.append(
                    f"{claims} prior claims exceed tolerance of {info['max_claims']}")
            if ok:
                reasons.append(
                    f"in appetite for NAICS {naics} (prefix {info['matched_prefix']}); "
                    f"writes {', '.join(covered)}")

            eligibility[carrier] = {
                "eligible": ok,
                "coverages_covered": covered,
                "coverages_gap": gap,
                "matched_prefix": info["matched_prefix"],
                "reasons": reasons,
            }

        kg_facts = {
            "submission_node": sub["submission_id"],
            "requested_coverages": sorted(requested),
            "candidate_carriers": [c for c, _ in candidates],
        }

        eligible_names = [c for c, e in eligibility.items() if e["eligible"]]
        trace.append(
            f"[A2 knowledge-graph] wrote {sub['submission_id']} to graph; "
            f"{len(candidates)} carriers in appetite by NAICS, "
            f"{len(eligible_names)} pass all rules: {', '.join(eligible_names) or 'none'}"
        )

        return {
            **state,
            "kg_facts": kg_facts,
            "eligibility": eligibility,
            "trace": trace,
        }
    finally:
        g.close()
