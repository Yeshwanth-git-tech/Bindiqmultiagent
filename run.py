"""
BindIQ runner.

Polls the (simulated) broker inbox, runs each submission through the six-agent
LangGraph pipeline, and prints the outcome plus the full agent trace.

    python run.py             # process all pending submissions
    python run.py SUB-1003    # process one submission by id

Set ANTHROPIC_API_KEY to use Claude for intake/rationale; otherwise a deterministic
offline stub runs. Set NEO4J_URI / USE_LLAMAINDEX / USE_PLAYWRIGHT / SMTP_HOST to
activate the production adapters.
"""
from __future__ import annotations

import sys

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from agents.a1_intake import _poll_inbox
from graph import build_graph
from state import BindIQState


def process(email: dict, app) -> BindIQState:
    initial: BindIQState = {"raw_email": email, "trace": [], "status": "running"}
    return app.invoke(initial)


def _print_result(state: BindIQState) -> None:
    sub = state.get("submission", {})
    dec = state.get("decision", {})
    elig = state.get("eligibility", {})
    print("=" * 72)
    print(f"{sub.get('submission_id')} — {sub.get('insured_name')} "
          f"[{state.get('status', '?').upper()}]")
    print("-" * 72)
    for line in state.get("trace", []):
        print("  " + line)
    print("-" * 72)

    # Matched carriers — the headline result of the three focus agents.
    print("  MATCHED CARRIERS:")
    eligible = [(c, e) for c, e in elig.items() if e["eligible"]]
    if not eligible:
        print("    (none — no carrier in appetite)")
    for carrier, e in eligible:
        print(f"    ✓ {carrier}: writes {', '.join(e['coverages_covered'])}")
        if e["coverages_gap"]:
            print(f"        (does not write: {', '.join(e['coverages_gap'])})")

    if dec.get("placements"):
        print("\n  PLACEMENT & PRICING:")
        for p in dec["placements"]:
            print(f"    → {p['carrier']}: {', '.join(p['coverages'])} "
                  f"= ${p['premium']:,.2f}")
        print(f"    TOTAL: ${dec.get('total_premium', 0):,.2f}")
    if dec.get("uncovered"):
        print(f"    UNPLACED: {', '.join(dec['uncovered'])}")
    print(f"\n  Rationale: {dec.get('rationale', '')}\n")


def main() -> None:
    app = build_graph()
    emails = _poll_inbox()
    if len(sys.argv) > 1:
        wanted = set(sys.argv[1:])
        emails = [e for e in emails if e["submission_id"] in wanted]

    print(f"BindIQ: {len(emails)} submission(s) in queue\n")
    summary = []
    for email in emails:
        state = process(email, app)
        _print_result(state)
        summary.append((state["submission"]["submission_id"],
                        state.get("status"),
                        state.get("decision", {}).get("total_premium", 0)))

    print("=" * 72)
    print("SUMMARY")
    for sid, status, prem in summary:
        print(f"  {sid}: {status:9s} ${prem:,.2f}")


if __name__ == "__main__":
    main()
