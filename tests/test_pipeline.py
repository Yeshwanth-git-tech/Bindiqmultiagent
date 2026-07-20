"""
Tests for the BindIQ pipeline. Run: python -m pytest tests/ -q  (or python tests/test_pipeline.py)

These run fully offline (deterministic stubs), so they're CI-safe with no keys.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.a1_intake import _poll_inbox
from graph import build_graph
from kg.graph import MemoryGraph
from agents import a4_decision


def _run_one(sub_id):
    app = build_graph()
    email = next(e for e in _poll_inbox() if e["submission_id"] == sub_id)
    return app.invoke({"raw_email": email, "trace": [], "status": "running"})


def test_intake_extracts_ground_truth():
    state = _run_one("SUB-1001")
    sub = state["submission"]
    assert sub["insured_name"] == "Copperpot Bistro LLC"
    assert sub["naics_code"] == "722511"
    assert set(sub["coverage_requested"]) == {"general_liability", "property"}
    assert sub["prior_claims"] == 0


def test_kg_eligibility_respects_declines():
    g = MemoryGraph()
    # Restaurant NAICS -> Summit yes, Ironclad declines, Beacon declines
    carriers = dict(g.carriers_for("722511"))
    assert "Summit Specialty" in carriers
    assert "Ironclad Mutual" not in carriers   # declines 7225
    assert "Beacon Professional" not in carriers


def test_kg_appetite_revenue_cap():
    g = MemoryGraph()
    # Summit restaurant appetite caps revenue at 3M
    _, info = next(c for c in g.carriers_for("722511") if c[0] == "Summit Specialty")
    assert info["max_revenue"] == 3_000_000


def test_multicarrier_placement_splits_lines():
    # Dental wants GL+property+professional; Summit writes GL/property,
    # Beacon writes professional -> should split across two carriers.
    state = _run_one("SUB-1003")
    carriers = {p["carrier"] for p in state["decision"]["placements"]}
    assert carriers == {"Summit Specialty", "Beacon Professional"}
    assert state["decision"]["outcome"] == "bind"


def test_decline_when_no_appetite():
    # Synthetic risk no carrier wants: NAICS 999999.
    sub = {"submission_id": "T-1", "coverage_requested": ["general_liability"],
           "naics_code": "999999", "annual_revenue": 100000,
           "employee_count": 1, "prior_claims": 0, "property_value": 0}
    placements, uncovered = a4_decision._select_placements(sub, {})
    assert placements == []
    assert uncovered == ["general_liability"]


def test_full_pipeline_matches_carrier_and_binds():
    state = _run_one("SUB-1004")
    assert state["status"] == "bound"
    # matched carrier is the headline result of the focus agents
    matched = [c for c, e in state["eligibility"].items() if e["eligible"]]
    assert matched == ["Ironclad Mutual"]
    assert state["portal_result"]["submissions"][0]["confirmation_no"].startswith("IM-")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
    print("\nAll tests passed.")
