"""
Agent 1 — Email Monitor / Intake.

Responsibilities:
  * Watch a (simulated) broker inbox for new submission emails with PDF attachments.
  * Extract raw text from the unstructured PDF.
  * Use the LLM to normalize the prose into the structured Submission record that
    the rest of the pipeline depends on.

PDF text extraction here uses pdfplumber. In the production BindIQ stack this is
where unstructured.io's partition_pdf() sits — it handles scanned/multi-column
ACORD forms and returns typed elements. pdfplumber is the drop-in for clean,
digitally-generated PDFs like our synthetic corpus. The swap point is isolated to
`_extract_text()`.
"""
from __future__ import annotations

import json
from pathlib import Path

import pdfplumber

from state import BindIQState, Submission
from utils.llm import complete_json

DATA = Path(__file__).resolve().parent.parent / "data"


def _extract_text(pdf_path: str) -> str:
    with pdfplumber.open(pdf_path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


EXTRACT_SYSTEM = (
    "You are an insurance intake specialist. You read broker submission emails and "
    "extract structured underwriting data. Return ONLY a JSON object."
)

EXTRACT_PROMPT = """Extract the following fields from this broker submission email into JSON.
Use these exact keys: insured_name, business_type, naics_code, annual_revenue (number),
employee_count (number), state (2-letter), coverage_requested (list of:
general_liability, property, workers_comp, professional_liability), property_value (number),
prior_claims (number).

Submission text:
---
{text}
---
Return only the JSON object."""


def _poll_inbox() -> list[dict]:
    """Simulated inbox poll. Each manifest entry stands in for one unread email."""
    manifest = json.loads((DATA / "manifest.json").read_text())
    emails = []
    for row in manifest:
        emails.append({
            "from": row["broker_email"],
            "broker_name": row["broker_name"],
            "subject": f"New Business — {row['ground_truth']['insured_name']}",
            "attachment": str(DATA.parent / row["pdf"]),
            "submission_id": row["submission_id"],
        })
    return emails


def run(state: BindIQState) -> BindIQState:
    """LangGraph node. Expects state['raw_email'] already selected by the runner."""
    email = state["raw_email"]
    trace = state.get("trace", [])
    errors: list[str] = []

    text = _extract_text(email["attachment"])
    fields = complete_json(
        EXTRACT_PROMPT.format(text=text),
        system=EXTRACT_SYSTEM,
    )

    sub: Submission = {
        "submission_id": email.get("submission_id", "UNKNOWN"),
        "broker_name": email.get("broker_name", ""),
        "broker_email": email.get("from", ""),
        "insured_name": fields.get("insured_name", ""),
        "business_type": fields.get("business_type", ""),
        "naics_code": str(fields.get("naics_code", "")),
        "annual_revenue": float(fields.get("annual_revenue", 0) or 0),
        "employee_count": int(fields.get("employee_count", 0) or 0),
        "state": fields.get("state", ""),
        "coverage_requested": fields.get("coverage_requested", []) or [],
        "property_value": float(fields.get("property_value", 0) or 0),
        "prior_claims": int(fields.get("prior_claims", 0) or 0),
        "raw_text": text,
    }

    for req in ("insured_name", "naics_code", "coverage_requested"):
        if not sub.get(req):
            errors.append(f"intake: missing {req}")

    trace.append(
        f"[A1 intake] {sub['submission_id']}: parsed '{sub['insured_name']}' "
        f"({sub['business_type']}, NAICS {sub['naics_code']}, "
        f"{len(sub['coverage_requested'])} coverages, {sub['prior_claims']} prior claims)"
    )

    return {
        **state,
        "submission": sub,
        "intake_errors": errors,
        "trace": trace,
        "status": "running",
    }
