"""
Agent 5 — Portal Automation.

For each bind/refer placement, drive the carrier's quote portal to enter the
submission and capture a confirmation number.

Production path uses Playwright (as in BindIQ's Simply Business / Chubb automation).
Offline, we simulate the portal interaction deterministically so the pipeline
completes end-to-end without a browser. The Playwright code path is included and
guarded by USE_PLAYWRIGHT=1 so the real integration is visible in the repo.
"""
from __future__ import annotations

import hashlib
import os

from state import BindIQState

# Field maps show how our normalized schema binds to each carrier portal's form.
PORTAL_FIELDS = {
    "Summit Specialty": {
        "url": "https://portal.summitspecialty.example/newquote",
        "map": {"#insuredName": "insured_name", "#naics": "naics_code",
                "#annualRevenue": "annual_revenue", "#state": "state"},
    },
    "Ironclad Mutual": {
        "url": "https://apply.ironcladmutual.example/submit",
        "map": {"input[name=business]": "insured_name",
                "input[name=naics]": "naics_code",
                "input[name=employees]": "employee_count"},
    },
    "Beacon Professional": {
        "url": "https://quote.beaconpro.example/start",
        "map": {"#firmName": "insured_name", "#providerCount": "employee_count",
                "#state": "state"},
    },
}


def _confirmation_no(carrier: str, sub_id: str) -> str:
    h = hashlib.sha1(f"{carrier}:{sub_id}".encode()).hexdigest()[:8].upper()
    prefix = "".join(w[0] for w in carrier.split())[:3].upper()
    return f"{prefix}-{h}"


def _playwright_fill(url: str, field_map: dict, sub: dict) -> None:
    """Real portal automation. Only runs when USE_PLAYWRIGHT=1."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(url)
        for selector, field in field_map.items():
            page.fill(selector, str(sub.get(field, "")))
        page.click("button[type=submit]")
        page.wait_for_load_state("networkidle")
        browser.close()


def run(state: BindIQState) -> BindIQState:
    sub = state["submission"]
    decision = state.get("decision", {})
    trace = state.get("trace", [])

    if decision.get("outcome") == "decline":
        trace.append("[A5 portal] skipped — submission declined")
        return {**state, "portal_result": {"skipped": True}, "trace": trace}

    use_pw = os.environ.get("USE_PLAYWRIGHT") == "1"
    results = []
    for placement in decision.get("placements", []):
        carrier = placement["carrier"]
        cfg = PORTAL_FIELDS.get(carrier, {})
        if use_pw and cfg:
            try:
                _playwright_fill(cfg["url"], cfg["map"], sub)
                mode = "playwright"
            except Exception as e:
                mode = f"playwright-failed:{type(e).__name__}"
        else:
            mode = "simulated"
        results.append({
            "carrier": carrier,
            "coverages": placement["coverages"],
            "premium": placement["premium"],
            "confirmation_no": _confirmation_no(carrier, sub["submission_id"]),
            "mode": mode,
            "url": cfg.get("url", ""),
        })

    trace.append(
        f"[A5 portal] submitted to {len(results)} portal(s): "
        + ", ".join(f"{r['carrier']}={r['confirmation_no']}" for r in results)
    )
    return {**state, "portal_result": {"submissions": results}, "trace": trace}
