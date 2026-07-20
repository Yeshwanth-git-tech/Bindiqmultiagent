"""
Populate Neo4j (Aura) with the full BindIQ knowledge graph, then print the Cypher
you paste into Neo4j Browser to visualize it.

Run:
    python scripts/export_graph.py

Requires in .env:
    NEO4J_URI=neo4j+s://<xxxx>.databases.neo4j.io
    NEO4J_USER=neo4j
    NEO4J_PASSWORD=<your-aura-password>

This writes the carrier appetite ontology (Carrier / Coverage / RiskClass with
WRITES / HAS_APPETITE / DECLINES edges) plus every submission and its REQUESTS
edges and — for auditability — an ELIGIBLE_WITH edge from each submission to each
carrier that passes all rules. That ELIGIBLE_WITH edge is the "matched carrier"
result Agent 2/4 produces, made visible in the graph.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# load .env if python-dotenv is present
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from neo4j import GraphDatabase

from agents.a1_intake import _poll_inbox
from graph import build_graph
from kg.graph import CARRIER_RULES

URI = os.environ.get("NEO4J_URI")
USER = os.environ.get("NEO4J_USER", "neo4j")
PWD = os.environ.get("NEO4J_PASSWORD")

VISUALIZE_CYPHER = "MATCH (n) RETURN n"


def seed_and_load():
    if not URI or not PWD:
        sys.exit("Set NEO4J_URI and NEO4J_PASSWORD in your .env first.")

    driver = GraphDatabase.driver(URI, auth=(USER, PWD))
    with driver.session() as s:
        # clean slate for a tidy screenshot
        s.run("MATCH (n) DETACH DELETE n")

        # --- ontology ---
        for rule in CARRIER_RULES:
            s.run("MERGE (c:Carrier {name:$n})", n=rule["carrier"])
            for cov in rule["writes"]:
                s.run("MATCH (c:Carrier {name:$c}) MERGE (cov:Coverage {name:$cov}) "
                      "MERGE (c)-[:WRITES]->(cov)", c=rule["carrier"], cov=cov)
            for prefix, (mr, mc) in rule["appetite"].items():
                s.run("MATCH (c:Carrier {name:$c}) MERGE (r:RiskClass {prefix:$p}) "
                      "MERGE (c)-[a:HAS_APPETITE]->(r) SET a.max_revenue=$mr, a.max_claims=$mc",
                      c=rule["carrier"], p=prefix, mr=mr, mc=mc)
            for prefix in rule["declines"]:
                s.run("MATCH (c:Carrier {name:$c}) MERGE (r:RiskClass {prefix:$p}) "
                      "MERGE (c)-[:DECLINES]->(r)", c=rule["carrier"], p=prefix)

        # --- run pipeline to get submissions + matched carriers ---
        app = build_graph()
        for email in _poll_inbox():
            state = app.invoke({"raw_email": email, "trace": [], "status": "running"})
            sub = state["submission"]
            s.run("MERGE (s:Submission {id:$id}) SET s.insured=$ins, s.naics=$naics, "
                  "s.revenue=$rev, s.employees=$emp, s.state=$st, s.prior_claims=$pc",
                  id=sub["submission_id"], ins=sub["insured_name"], naics=sub["naics_code"],
                  rev=sub["annual_revenue"], emp=sub["employee_count"],
                  st=sub["state"], pc=sub["prior_claims"])
            for cov in sub["coverage_requested"]:
                s.run("MATCH (s:Submission {id:$id}) MERGE (cov:Coverage {name:$cov}) "
                      "MERGE (s)-[:REQUESTS]->(cov)", id=sub["submission_id"], cov=cov)
            # matched-carrier edges (the Agent 2/4 result, materialized in the graph)
            for carrier, e in state.get("eligibility", {}).items():
                if e["eligible"]:
                    s.run("MATCH (s:Submission {id:$id}), (c:Carrier {name:$c}) "
                          "MERGE (s)-[m:ELIGIBLE_WITH]->(c) "
                          "SET m.coverages=$cov",
                          id=sub["submission_id"], c=carrier,
                          cov=e["coverages_covered"])
            print(f"  loaded {sub['submission_id']} — {sub['insured_name']}: "
                  f"matched {[c for c,ex in state['eligibility'].items() if ex['eligible']]}")

        # counts
        counts = s.run(
            "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY label").data()
    driver.close()

    print("\nNode counts:")
    for row in counts:
        print(f"  {row['label']}: {row['n']}")
    print("\n" + "=" * 60)
    print("Now open Neo4j Browser (Aura console) and run:")
    print(f"    {VISUALIZE_CYPHER}")
    print("to see the whole graph. For just the matched carriers, run:")
    print("    MATCH p=(s:Submission)-[:ELIGIBLE_WITH]->(:Carrier) RETURN p")
    print("=" * 60)


if __name__ == "__main__":
    seed_and_load()
