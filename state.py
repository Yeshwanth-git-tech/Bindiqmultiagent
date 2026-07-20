"""
Shared memory space for the BindIQ agent graph.

Every agent in the pipeline reads from and writes to this single TypedDict.
LangGraph threads one instance of this through all six nodes, so an agent's
output becomes the next agent's input without any external message bus.
"""
from __future__ import annotations

from typing import Any, Optional, TypedDict


class Submission(TypedDict, total=False):
    """Structured fields lifted out of an unstructured broker email + PDF."""
    submission_id: str
    broker_name: str
    broker_email: str
    insured_name: str
    business_type: str          # e.g. "restaurant", "contractor"
    naics_code: str
    annual_revenue: float
    employee_count: int
    state: str
    coverage_requested: list[str]   # e.g. ["general_liability", "property"]
    property_value: float
    prior_claims: int
    raw_text: str               # full extracted text, kept for RAG/audit


class BindIQState(TypedDict, total=False):
    # --- Agent 1: email monitor / intake ---
    raw_email: dict[str, Any]           # {from, subject, body, attachments}
    submission: Submission              # normalized structured record
    intake_errors: list[str]

    # --- Agent 2: knowledge graph ---
    kg_facts: dict[str, Any]            # entities + relationships written to KG
    eligibility: dict[str, Any]         # per-carrier eligibility from ontology rules

    # --- Agent 3: RAG ---
    retrieved_context: list[dict[str, Any]]   # policy passages w/ scores + source
    rag_summary: str

    # --- Agent 4: decision maker ---
    decision: dict[str, Any]            # {carrier, coverages, premium, rationale}
    declined: bool

    # --- Agent 5: portal automation ---
    portal_result: dict[str, Any]       # {carrier, confirmation_no, screenshot}

    # --- Agent 6: quote-to-bind ---
    notification: dict[str, Any]        # {to, subject, body, sent}

    # --- pipeline meta ---
    trace: list[str]                    # human-readable step log
    status: str                         # running | bound | declined | error
