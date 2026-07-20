"""
Agent 6 — Quote-to-Bind Notification.

Composes the broker-facing email confirming the outcome (bound / referred /
declined) with placement details and confirmation numbers, and "sends" it.

Production path uses SMTP (or an email API). Offline, the message is composed and
returned in state without a network send, guarded by SMTP_HOST so the real path
is present but inert by default.
"""
from __future__ import annotations

import os

from state import BindIQState


def _compose(state: BindIQState) -> dict:
    sub = state["submission"]
    decision = state.get("decision", {})
    portal = state.get("portal_result", {})
    outcome = decision.get("outcome", "decline")

    subject_map = {
        "bind": f"BOUND — {sub['insured_name']} ({sub['submission_id']})",
        "refer": f"REFERRED — {sub['insured_name']} ({sub['submission_id']})",
        "decline": f"DECLINED — {sub['insured_name']} ({sub['submission_id']})",
    }
    lines = [
        f"Hi {sub.get('broker_name', 'there')},",
        "",
        f"Re: {sub['insured_name']} — submission {sub['submission_id']}",
        "",
    ]

    if outcome == "decline":
        lines += [
            "Unfortunately we were unable to place this risk with our current "
            "carrier panel. Rationale:",
            f"  {decision.get('rationale', '')}",
        ]
    else:
        verb = "bound" if outcome == "bind" else "quoted (pending underwriter referral)"
        lines.append(f"The following coverage has been {verb}:")
        for r in portal.get("submissions", []):
            lines.append(
                f"  • {r['carrier']}: {', '.join(r['coverages'])} "
                f"— ${r['premium']:,.2f}  (conf# {r['confirmation_no']})")
        if decision.get("uncovered"):
            lines.append(
                f"  • Not placed: {', '.join(decision['uncovered'])} "
                "— no carrier in appetite; please advise.")
        lines += [
            f"  Total premium: ${decision.get('total_premium', 0):,.2f}",
            "",
            f"Rationale: {decision.get('rationale', '')}",
        ]

    lines += ["", "— BindIQ Automated Underwriting"]
    return {
        "to": sub.get("broker_email", ""),
        "subject": subject_map.get(outcome, "Submission update"),
        "body": "\n".join(lines),
    }


def _smtp_send(msg: dict) -> bool:
    import smtplib
    from email.mime.text import MIMEText
    m = MIMEText(msg["body"])
    m["Subject"] = msg["subject"]
    m["From"] = os.environ.get("SMTP_FROM", "underwriting@bindiq.example")
    m["To"] = msg["to"]
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", 587))) as s:
        s.starttls()
        if os.environ.get("SMTP_USER"):
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        s.send_message(m)
    return True


def run(state: BindIQState) -> BindIQState:
    trace = state.get("trace", [])
    msg = _compose(state)

    sent = False
    if os.environ.get("SMTP_HOST"):
        try:
            sent = _smtp_send(msg)
        except Exception as e:
            trace.append(f"[A6 notify] SMTP send failed: {type(e).__name__}")
    msg["sent"] = sent

    outcome = state.get("decision", {}).get("outcome", "decline")
    final_status = {"bind": "bound", "refer": "referred", "decline": "declined"}[outcome]

    trace.append(
        f"[A6 notify] composed {('and sent ' if sent else '')}"
        f"'{msg['subject']}' to {msg['to']}"
    )
    return {**state, "notification": msg, "trace": trace, "status": final_status}
