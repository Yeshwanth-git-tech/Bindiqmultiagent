"""
Agent 4 — Decision Maker (FOCUS AGENT).

Consumes:
  * state['eligibility']       from Agent 2 (which carriers can write what)
  * state['retrieved_context'] from Agent 3 (pricing rules, binding authority)

Produces state['decision']:
  {
    outcome: "bind" | "refer" | "decline",
    placements: [ {carrier, coverages, premium}, ... ],
    uncovered: [...],          # requested coverages no eligible carrier writes
    rationale: "...",          # LLM-written narrative grounded in the above
  }

Design: premium computation is a deterministic rating engine (below), NOT the LLM.
The LLM only writes the human-readable rationale. This keeps money math auditable
and reproducible while still giving underwriters a natural-language explanation.
Rating parameters mirror the pricing guidance in the policy corpus so the numbers
are traceable back to a retrievable source.
"""
from __future__ import annotations

from state import BindIQState
from utils.llm import complete

# Rating params mirror data/policies/*.txt pricing guidance.
RATING = {
    "Summit Specialty": {
        "general_liability": {"per_1k_rev": 0.85},
        "property": {"per_100_val": 0.40},
        "clean_credit": 0.10, "claim_surcharge": 0.15,
    },
    "Ironclad Mutual": {
        "general_liability": {"per_1k_rev": 1.20},
        "workers_comp": {"per_employee": 450.0},
        "clean_credit": 0.0, "claim_surcharge": 0.12,
    },
    "Beacon Professional": {
        "professional_liability": {"per_provider": 2800.0},
        "general_liability": {"per_1k_rev": 0.90},
        "property": {"per_100_val": 0.40},
        "clean_credit": 0.0, "claim_surcharge": 0.20,
    },
}


def _premium(carrier: str, coverage: str, sub: dict) -> float | None:
    params = RATING.get(carrier, {}).get(coverage)
    if not params:
        return None
    rev = sub.get("annual_revenue", 0) or 0
    val = sub.get("property_value", 0) or 0
    emp = sub.get("employee_count", 0) or 0
    claims = sub.get("prior_claims", 0) or 0

    if "per_1k_rev" in params:
        base = rev / 1000 * params["per_1k_rev"]
    elif "per_100_val" in params:
        base = val / 100 * params["per_100_val"]
    elif "per_employee" in params:
        base = emp * params["per_employee"]
    elif "per_provider" in params:
        # provider count ~ employees for professional lines demo
        base = max(1, emp // 3) * params["per_provider"]
    else:
        return None

    rating = RATING[carrier]
    if claims == 0:
        base *= (1 - rating["clean_credit"])
    else:
        base *= (1 + rating["claim_surcharge"] * claims)
    return round(base, 2)


def _select_placements(sub: dict, eligibility: dict) -> tuple[list[dict], list[str]]:
    """Greedy multi-carrier placement: for each requested coverage, pick the
    eligible carrier that writes it (cheapest if multiple)."""
    requested = sub.get("coverage_requested", [])
    placements_by_carrier: dict[str, dict] = {}
    uncovered = []

    for cov in requested:
        best = None  # (carrier, premium)
        for carrier, e in eligibility.items():
            if not e["eligible"] or cov not in e["coverages_covered"]:
                continue
            prem = _premium(carrier, cov, sub)
            if prem is None:
                continue
            if best is None or prem < best[1]:
                best = (carrier, prem)
        if best is None:
            uncovered.append(cov)
        else:
            carrier, prem = best
            placements_by_carrier.setdefault(
                carrier, {"carrier": carrier, "coverages": [], "premium": 0.0})
            placements_by_carrier[carrier]["coverages"].append(cov)
            placements_by_carrier[carrier]["premium"] = round(
                placements_by_carrier[carrier]["premium"] + prem, 2)

    return list(placements_by_carrier.values()), uncovered


def run(state: BindIQState) -> BindIQState:
    sub = state["submission"]
    eligibility = state.get("eligibility", {})
    context = state.get("retrieved_context", [])
    trace = state.get("trace", [])

    placements, uncovered = _select_placements(sub, eligibility)

    if not placements:
        outcome = "decline"
    elif uncovered:
        outcome = "refer"   # partial placement -> human underwriter
    else:
        outcome = "bind"

    total = round(sum(p["premium"] for p in placements), 2)

    # LLM writes the rationale, grounded in the structured decision + retrieved rules.
    ctx = "\n".join(f"- [{c['source']}] {c['text'][:180]}" for c in context[:4])
    place_desc = "; ".join(
        f"{p['carrier']} for {', '.join(p['coverages'])} at ${p['premium']:,.2f}"
        for p in placements) or "no carrier"
    rationale = complete(
        f"Write a 2-3 sentence underwriting decision rationale.\n"
        f"Outcome: {outcome}. Placements: {place_desc}. "
        f"Uncovered coverages: {uncovered or 'none'}.\n"
        f"Retrieved rules:\n{ctx}\n"
        f"Recommend a carrier placement and justify it from the rules.",
        system="You are a commercial underwriter. Be specific and cite the rule basis. "
               "Return plain prose only — no markdown, no bold, no headers.",
    )

    decision = {
        "outcome": outcome,
        "placements": placements,
        "uncovered": uncovered,
        "total_premium": total,
        "rationale": rationale.strip(),
    }

    trace.append(
        f"[A4 decision] outcome={outcome}, "
        f"{len(placements)} placement(s), total ${total:,.2f}"
        + (f", uncovered={uncovered}" if uncovered else "")
    )

    return {
        **state,
        "decision": decision,
        "declined": outcome == "decline",
        "status": {"bind": "bound", "refer": "referred", "decline": "declined"}[outcome],
        "trace": trace,
    }
