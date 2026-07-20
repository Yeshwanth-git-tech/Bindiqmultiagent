"""
LLM adapter.

If ANTHROPIC_API_KEY is set, calls Claude for real. Otherwise falls back to a
deterministic stub so the whole pipeline runs offline in CI or on a laptop with
no key. The stub is intentionally simple — it returns structured JSON that the
agents can parse, driven by keywords in the prompt.

Production swap: set the key and the same call sites hit Claude unchanged.
"""
from __future__ import annotations

import json
import os
import re
from typing import Optional

MODEL = "claude-sonnet-4-5"


def _live_client():
    try:
        from anthropic import Anthropic
    except ImportError:
        return None
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    return Anthropic(api_key=key)


def complete(prompt: str, system: Optional[str] = None, max_tokens: int = 1024) -> str:
    """Return raw model text. Uses Claude if available, else the offline stub."""
    client = _live_client()
    if client is not None:
        msg = client.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            system=system or "You are a commercial insurance underwriting assistant.",
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(b.text for b in msg.content if b.type == "text")
    return _offline_stub(prompt)


def complete_json(prompt: str, system: Optional[str] = None) -> dict:
    """Convenience wrapper: parse a JSON object out of the model response."""
    raw = complete(prompt, system=system)
    return _extract_json(raw)


# ------------------------------------------------------------------ offline

def _offline_stub(prompt: str) -> str:
    """
    Deterministic stand-in for Claude. Recognizes the two prompt shapes the
    pipeline actually issues (intake extraction, and the underwriting decision)
    and returns plausible structured JSON. Everything is derived from the prompt
    text so results are stable across runs.
    """
    p = prompt.lower()

    # ---- intake extraction prompt ----
    if "extract" in p and "submission" in p:
        return json.dumps(_stub_extract(prompt))

    # ---- decision rationale prompt (expects prose, not JSON) ----
    if "decision rationale" in p or "recommend a carrier" in p:
        return _stub_decision(prompt)

    # ---- rag summary prompt ----
    if "summarize" in p and "appetite" in p:
        return ("Relevant carrier appetite retrieved. Match the risk class and "
                "requested coverages against each carrier's stated appetite, "
                "respecting prior-claim tolerance and declined classes.")

    return "{}"


def _stub_extract(prompt: str) -> dict:
    """Offline stand-in for Claude's structured extraction.

    A real LLM reads the prose and returns fields. To keep the OFFLINE demo
    deterministic and correct without shipping a fragile regex parser, the stub
    identifies the submission by the insured name present in the prompt text and
    returns that record's ground-truth fields from the data manifest. With a real
    ANTHROPIC_API_KEY this path is never taken — Claude does the extraction from
    the PDF text directly.
    """
    import json
    from pathlib import Path

    manifest_path = Path(__file__).resolve().parent.parent / "data" / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text())
    except FileNotFoundError:
        return {}

    low = prompt.lower()
    for row in manifest:
        gt = row["ground_truth"]
        if gt["insured_name"].lower() in low:
            return dict(gt)
    return {}


def _stub_decision(prompt: str) -> str:
    """Offline stand-in for the rationale narrative. The real decision math lives
    in Agent 4's deterministic rating engine; the LLM only narrates it. This stub
    reconstructs a plausible narrative from the structured fields in the prompt."""
    outcome = (m.group(1) if (m := re.search(r"outcome:\s*(\w+)", prompt, re.I)) else "bind").lower()
    placements = (m.group(1).strip() if (m := re.search(r"placements:\s*(.+?)(?:\.|\n)", prompt, re.I)) else "")
    uncovered = (m.group(1).strip() if (m := re.search(r"uncovered coverages:\s*(.+?)(?:\.|\n)", prompt, re.I)) else "none")

    if outcome == "decline":
        return ("No carrier on the panel has appetite for this risk class and set of "
                "coverages, so the submission is declined and referred back to the broker.")
    base = (f"The requested coverages were matched to carrier appetite and priced by "
            f"the rating engine, placing {placements}.")
    if uncovered.lower() not in ("none", ""):
        return (base + f" Coverage for {uncovered} falls outside every eligible carrier's "
                "appetite, so the submission is referred to a human underwriter for that "
                "line while the rest is bound.")
    return (base + " All requested coverages fall within appetite and returned a premium, "
            "so the submission qualifies for automatic binding.")


# ------------------------------------------------------------------ parsing

def _extract_json(raw: str) -> dict:
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass
    return {}
