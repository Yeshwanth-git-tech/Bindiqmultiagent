"""
Synthetic data generator.

Produces:
  1. Broker submission PDFs (unstructured, prose-style ACORD-ish emails)
     -> data/submissions/*.pdf  + a manifest of the ground-truth fields
  2. Carrier policy / appetite documents (the RAG corpus)
     -> data/policies/*.txt

No real data, no external APIs. Everything is seeded for reproducibility.
"""
from __future__ import annotations

import json
import os
import random
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).parent
SUB_DIR = HERE / "submissions"
POL_DIR = HERE / "policies"

random.seed(42)

BROKERS = [
    ("Meredith Alvarez", "malvarez@brightlinebrokers.com"),
    ("Devon Chu", "dchu@keystone-insure.com"),
    ("Priya Nair", "pnair@atlasrisk.com"),
]

BUSINESSES = [
    {"insured": "Copperpot Bistro LLC", "type": "restaurant", "naics": "722511",
     "revenue": 1_250_000, "employees": 22, "state": "CT", "prop": 480_000,
     "coverage": ["general_liability", "property"], "claims": 0},
    {"insured": "Ridgeline Contracting Inc", "type": "contractor", "naics": "236220",
     "revenue": 4_800_000, "employees": 41, "state": "MA", "prop": 150_000,
     "coverage": ["general_liability", "workers_comp"], "claims": 2},
    {"insured": "Harbor Point Dental", "type": "dental_office", "naics": "621210",
     "revenue": 2_100_000, "employees": 14, "state": "NY", "prop": 320_000,
     "coverage": ["general_liability", "property", "professional_liability"], "claims": 1},
    {"insured": "Vanguard Auto Detailing", "type": "auto_service", "naics": "811192",
     "revenue": 690_000, "employees": 8, "state": "NJ", "prop": 95_000,
     "coverage": ["general_liability"], "claims": 0},
]

EMAIL_TEMPLATES = [
    # Deliberately prose-y / unstructured so intake extraction is non-trivial.
    """Hi team,

Hope you're well. I've got a new submission for you — {insured}, a {type} operation
based in {state}. They're looking to get {cov_phrase} in place before their current
policy lapses at month end.

A few details from my conversation with the client: they did roughly ${revenue:,.0f}
in revenue last year and currently have {employees} employees on payroll. The building
contents and equipment run about ${prop:,.0f} in value. {claims_phrase}

Their NAICS is {naics}. Let me know what carriers might have appetite here and what
kind of pricing we're looking at.

Thanks,
{broker}
""",
    """Good morning,

New business opportunity — please quote {insured}. This is a {type} risk in {state}.

The insured is requesting {cov_phrase}. Financials: about ${revenue:,.0f} annual
revenue, {employees} staff. Property/contents value approximately ${prop:,.0f}.
NAICS code {naics}. {claims_phrase}

Appreciate a quick turnaround on this one — the client is shopping and I'd like to
get ahead of it.

Best,
{broker}
""",
]


def _cov_phrase(cov: list[str]) -> str:
    pretty = {
        "general_liability": "general liability",
        "property": "commercial property",
        "workers_comp": "workers' compensation",
        "professional_liability": "professional liability",
    }
    names = [pretty.get(c, c) for c in cov]
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def _claims_phrase(n: int) -> str:
    if n == 0:
        return "No prior claims in the last five years — clean loss history."
    if n == 1:
        return "One prior claim on record (minor, closed) in the past five years."
    return f"They've had {n} prior claims in the last five years; loss runs attached."


def generate_submissions() -> list[dict]:
    SUB_DIR.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    manifest = []

    for i, biz in enumerate(BUSINESSES):
        broker_name, broker_email = BROKERS[i % len(BROKERS)]
        template = EMAIL_TEMPLATES[i % len(EMAIL_TEMPLATES)]
        body = template.format(
            insured=biz["insured"],
            type=biz["type"].replace("_", " "),
            state=biz["state"],
            cov_phrase=_cov_phrase(biz["coverage"]),
            revenue=biz["revenue"],
            employees=biz["employees"],
            prop=biz["prop"],
            naics=biz["naics"],
            claims_phrase=_claims_phrase(biz["claims"]),
            broker=broker_name,
        )
        sub_id = f"SUB-{1001 + i}"
        pdf_path = SUB_DIR / f"{sub_id}.pdf"

        doc = SimpleDocTemplate(str(pdf_path), pagesize=letter)
        story = [
            Paragraph(f"Commercial Insurance Submission — {sub_id}", styles["Title"]),
            Spacer(1, 12),
            Paragraph(f"From: {broker_name} &lt;{broker_email}&gt;", styles["Normal"]),
            Paragraph(f"Subject: New Business — {biz['insured']}", styles["Normal"]),
            Spacer(1, 16),
        ]
        for para in body.strip().split("\n\n"):
            story.append(Paragraph(para.replace("\n", "<br/>"), styles["Normal"]))
            story.append(Spacer(1, 10))
        doc.build(story)

        manifest.append({
            "submission_id": sub_id,
            "pdf": str(pdf_path.relative_to(HERE.parent)),
            "broker_name": broker_name,
            "broker_email": broker_email,
            "ground_truth": {
                "insured_name": biz["insured"],
                "business_type": biz["type"],
                "naics_code": biz["naics"],
                "annual_revenue": biz["revenue"],
                "employee_count": biz["employees"],
                "state": biz["state"],
                "coverage_requested": biz["coverage"],
                "property_value": biz["prop"],
                "prior_claims": biz["claims"],
            },
        })

    (HERE / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


# ---- Carrier policy / appetite corpus (RAG source) ----

POLICIES = {
    "carrier_summit_appetite.txt": """SUMMIT SPECIALTY INSURANCE — UNDERWRITING APPETITE GUIDE

Summit Specialty writes small-to-mid commercial risks in the Northeast US.

APPETITE — PREFERRED CLASSES
Restaurants and food service (NAICS 722xxx): preferred when annual revenue is
below $3,000,000 and the insured has no more than one prior liability claim in the
trailing five years. General liability and commercial property both available.
Property limits up to $1,000,000 in contents value.

Dental and medical offices (NAICS 6212xx, 6211xx): acceptable for general liability
and property. Professional liability is NOT written by Summit and must be placed
elsewhere.

DECLINED CLASSES
Summit does not write workers' compensation. Summit declines contractors engaged in
structural or heavy construction (NAICS 236xxx).

PRICING GUIDANCE
Restaurant GL base rate is approximately $0.85 per $1,000 of revenue. Property is
rated at roughly $0.40 per $100 of insured contents value. A clean loss history
earns a 10% credit; each prior claim adds a 15% surcharge.
""",
    "carrier_ironclad_appetite.txt": """IRONCLAD MUTUAL — CARRIER APPETITE AND RULES

Ironclad Mutual specializes in contractors and trades across the Eastern seaboard.

APPETITE — PREFERRED CLASSES
Contractors, including general and specialty trades (NAICS 236xxx, 238xxx): strong
appetite. Ironclad writes general liability and workers' compensation for these
classes. Revenue up to $10,000,000 is acceptable. Up to three prior claims may be
considered with a surcharge.

Auto services and detailing (NAICS 8111xx): acceptable for general liability only.

DECLINED CLASSES
Ironclad does not write restaurants or food service. Professional liability is
outside appetite.

PRICING GUIDANCE
Contractor GL base rate is approximately $1.20 per $1,000 of revenue. Workers'
compensation is quoted per class code and headcount; base is $450 per employee for
low-hazard trades. Each prior claim adds a 12% surcharge; there is no clean-history
credit on contractor business.
""",
    "carrier_beacon_appetite.txt": """BEACON PROFESSIONAL LINES — APPETITE STATEMENT

Beacon focuses on professional liability and allied healthcare risks.

APPETITE — PREFERRED CLASSES
Dental and medical offices (NAICS 6212xx): Beacon's core class. Professional
liability, general liability, and property all available. No revenue cap for
professional lines; up to two prior claims considered.

Professional services firms generally: professional liability available nationwide.

DECLINED CLASSES
Beacon does not write restaurants, contractors, or auto services. Workers'
compensation is not offered.

PRICING GUIDANCE
Professional liability for dental offices is rated per provider; base is $2,800 per
licensed provider annually. General liability and property follow standard small
commercial rates. One prior claim adds a 20% surcharge to professional lines.
""",
    "underwriting_rules_general.txt": """GENERAL UNDERWRITING RULES (ALL CARRIERS)

BINDING AUTHORITY
A submission may be bound automatically when: the risk falls within a carrier's
stated appetite, the requested coverages are all offered by that carrier, prior
claims do not exceed the carrier's stated tolerance, and the indicated premium is
returned by the rating step. Otherwise the submission is referred to a human
underwriter or declined.

COVERAGE DEFINITIONS
General liability (GL) covers third-party bodily injury and property damage.
Commercial property covers the insured's building contents and equipment.
Workers' compensation covers employee injury and is mandatory in most states for
businesses with employees. Professional liability (E&O) covers negligence in
professional services.

MULTI-CARRIER PLACEMENT
When no single carrier can write all requested coverages, the requested lines may be
split across carriers. For example, a dental office needing property plus
professional liability may place property with one carrier and professional
liability with a specialist such as Beacon.
""",
}


def generate_policies() -> None:
    POL_DIR.mkdir(parents=True, exist_ok=True)
    for name, text in POLICIES.items():
        (POL_DIR / name).write_text(text.strip() + "\n")


if __name__ == "__main__":
    m = generate_submissions()
    generate_policies()
    print(f"Generated {len(m)} submission PDFs -> {SUB_DIR}")
    print(f"Generated {len(POLICIES)} policy docs -> {POL_DIR}")
    for row in m:
        gt = row["ground_truth"]
        print(f"  {row['submission_id']}: {gt['insured_name']} "
              f"({gt['business_type']}, {gt['state']}, {len(gt['coverage_requested'])} coverages)")
