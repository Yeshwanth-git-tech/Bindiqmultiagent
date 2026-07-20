"""
Knowledge graph backend.

Two interchangeable implementations behind one interface:
  * Neo4jGraph  — real Cypher against a Neo4j instance (matches production BindIQ).
  * MemoryGraph — networkx, zero-setup, used when NEO4J_URI is unset.

The ontology (node/edge types) is identical in both; only the storage differs.

Ontology
--------
Nodes:
  (:Submission {id, insured, naics, revenue, employees, state, prior_claims})
  (:Coverage   {name})
  (:Carrier    {name})
  (:RiskClass  {naics_prefix, label})

Edges:
  (:Submission)-[:REQUESTS]->(:Coverage)
  (:Submission)-[:IN_CLASS]->(:RiskClass)
  (:Carrier)-[:WRITES]->(:Coverage)
  (:Carrier)-[:HAS_APPETITE {max_revenue, max_claims}]->(:RiskClass)
  (:Carrier)-[:DECLINES]->(:RiskClass)
"""
from __future__ import annotations

import os
from typing import Any, Optional

import networkx as nx


# --- ontology seed data (carrier appetite as graph facts) ----------------

CARRIER_RULES = [
    # carrier, writes coverages, appetite {naics_prefix: (max_rev, max_claims)}, declines prefixes
    {
        "carrier": "Summit Specialty",
        "writes": ["general_liability", "property"],
        "appetite": {"7225": (3_000_000, 1), "6212": (None, 2), "6211": (None, 2)},
        "declines": ["236", "238"],  # contractors
        "no_workers_comp": True,
    },
    {
        "carrier": "Ironclad Mutual",
        "writes": ["general_liability", "workers_comp"],
        "appetite": {"236": (10_000_000, 3), "238": (10_000_000, 3), "8111": (None, 3)},
        "declines": ["7225"],  # restaurants
        "no_workers_comp": False,
    },
    {
        "carrier": "Beacon Professional",
        "writes": ["general_liability", "property", "professional_liability"],
        "appetite": {"6212": (None, 2), "6211": (None, 2)},
        "declines": ["7225", "236", "8111"],
        "no_workers_comp": True,
    },
]


class MemoryGraph:
    """networkx implementation of the ontology. No external service."""

    def __init__(self) -> None:
        self.g = nx.MultiDiGraph()
        self._seed_carriers()

    def _seed_carriers(self) -> None:
        for rule in CARRIER_RULES:
            c = rule["carrier"]
            self.g.add_node(("Carrier", c), label="Carrier")
            for cov in rule["writes"]:
                self.g.add_node(("Coverage", cov), label="Coverage")
                self.g.add_edge(("Carrier", c), ("Coverage", cov), rel="WRITES")
            for prefix, (max_rev, max_claims) in rule["appetite"].items():
                rc = ("RiskClass", prefix)
                self.g.add_node(rc, label="RiskClass")
                self.g.add_edge(("Carrier", c), rc, rel="HAS_APPETITE",
                                max_revenue=max_rev, max_claims=max_claims)
            for prefix in rule["declines"]:
                rc = ("RiskClass", prefix)
                self.g.add_node(rc, label="RiskClass")
                self.g.add_edge(("Carrier", c), rc, rel="DECLINES")

    def write_submission(self, sub: dict[str, Any]) -> None:
        s = ("Submission", sub["submission_id"])
        self.g.add_node(s, label="Submission", **{
            k: sub.get(k) for k in
            ("insured_name", "naics_code", "annual_revenue", "employee_count",
             "state", "prior_claims")
        })
        for cov in sub.get("coverage_requested", []):
            self.g.add_node(("Coverage", cov), label="Coverage")
            self.g.add_edge(s, ("Coverage", cov), rel="REQUESTS")

    def carriers_for(self, naics: str) -> list[tuple[str, dict]]:
        """Return carriers whose appetite matches this NAICS prefix (longest match)."""
        out = []
        for rule in CARRIER_RULES:
            match = None
            for prefix, limits in rule["appetite"].items():
                if naics.startswith(prefix):
                    if match is None or len(prefix) > len(match[0]):
                        match = (prefix, limits)
            declined = any(naics.startswith(p) for p in rule["declines"])
            if match and not declined:
                out.append((rule["carrier"], {
                    "matched_prefix": match[0],
                    "max_revenue": match[1][0],
                    "max_claims": match[1][1],
                    "writes": rule["writes"],
                }))
        return out

    def close(self) -> None:
        pass


class Neo4jGraph:
    """Production adapter. Same interface; Cypher underneath."""

    def __init__(self, uri: str, user: str, password: str) -> None:
        from neo4j import GraphDatabase
        self.driver = GraphDatabase.driver(uri, auth=(user, password))
        self._seed_carriers()

    def _run(self, cypher: str, **params):
        with self.driver.session() as s:
            return list(s.run(cypher, **params))

    def _seed_carriers(self) -> None:
        for rule in CARRIER_RULES:
            self._run("MERGE (c:Carrier {name:$name})", name=rule["carrier"])
            for cov in rule["writes"]:
                self._run(
                    "MATCH (c:Carrier {name:$c}) MERGE (cov:Coverage {name:$cov}) "
                    "MERGE (c)-[:WRITES]->(cov)", c=rule["carrier"], cov=cov)
            for prefix, (mr, mc) in rule["appetite"].items():
                self._run(
                    "MATCH (c:Carrier {name:$c}) MERGE (r:RiskClass {prefix:$p}) "
                    "MERGE (c)-[a:HAS_APPETITE]->(r) "
                    "SET a.max_revenue=$mr, a.max_claims=$mc",
                    c=rule["carrier"], p=prefix, mr=mr, mc=mc)
            for prefix in rule["declines"]:
                self._run(
                    "MATCH (c:Carrier {name:$c}) MERGE (r:RiskClass {prefix:$p}) "
                    "MERGE (c)-[:DECLINES]->(r)", c=rule["carrier"], p=prefix)

    def write_submission(self, sub: dict[str, Any]) -> None:
        self._run(
            "MERGE (s:Submission {id:$id}) SET s += $props",
            id=sub["submission_id"],
            props={k: sub.get(k) for k in
                   ("insured_name", "naics_code", "annual_revenue",
                    "employee_count", "state", "prior_claims")})
        for cov in sub.get("coverage_requested", []):
            self._run(
                "MATCH (s:Submission {id:$id}) MERGE (cov:Coverage {name:$cov}) "
                "MERGE (s)-[:REQUESTS]->(cov)",
                id=sub["submission_id"], cov=cov)

    def carriers_for(self, naics: str) -> list[tuple[str, dict]]:
        rows = self._run(
            "MATCH (c:Carrier)-[a:HAS_APPETITE]->(r:RiskClass) "
            "WHERE $naics STARTS WITH r.prefix "
            "AND NOT EXISTS { MATCH (c)-[:DECLINES]->(d:RiskClass) "
            "                 WHERE $naics STARTS WITH d.prefix } "
            "RETURN c.name AS carrier, r.prefix AS prefix, "
            "a.max_revenue AS mr, a.max_claims AS mc "
            "ORDER BY size(r.prefix) DESC", naics=naics)
        out = []
        for row in rows:
            writes = [w["cov"] for w in self._run(
                "MATCH (c:Carrier {name:$c})-[:WRITES]->(cov) RETURN cov.name AS cov",
                c=row["carrier"])]
            out.append((row["carrier"], {
                "matched_prefix": row["prefix"], "max_revenue": row["mr"],
                "max_claims": row["mc"], "writes": writes}))
        return out

    def close(self) -> None:
        self.driver.close()


def get_graph():
    """Factory: Neo4j if configured, else in-memory."""
    uri = os.environ.get("NEO4J_URI")
    if uri:
        return Neo4jGraph(uri, os.environ.get("NEO4J_USER", "neo4j"),
                          os.environ.get("NEO4J_PASSWORD", "neo4j"))
    return MemoryGraph()
