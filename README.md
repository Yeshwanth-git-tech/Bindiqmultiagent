<div align="center">

# ⬡ BindIQ

### Agentic Insurance Underwriting — from a broker's email to a bound quote, autonomously

*A six-agent [LangGraph](https://github.com/langchain-ai/langgraph) pipeline that reads an unstructured broker submission, reasons over an ontology-backed knowledge graph, retrieves carrier rules with cloud RAG, and lets Claude make an auditable underwriting decision.*

<br>

`LangGraph` · `Neo4j Aura` · `LlamaIndex Cloud` · `Claude` · `Playwright`

<br>

**Eligibility is decided by graph queries. Premiums by a deterministic rating engine. The LLM handles language — never the math.**
*That separation is the whole design: every accept / decline / dollar figure is reproducible and explainable.*

</div>

---

## The problem

Commercial insurance brokers lose **5–7 days** moving a client from submission to a bound policy. A submission lands as an unstructured email with a PDF, and a human has to read it, work out which carriers have appetite for that class of business, look up each carrier's pricing and binding rules, key the data into separate carrier portals, and email the broker back.

**BindIQ automates that entire path** with six cooperating agents sharing one memory space — turning a multi-day manual workflow into a single autonomous run, while keeping every decision auditable.

---

## Architecture

```
                    ┌─────────────────── shared BindIQState ───────────────────┐
                    │                                                           │
   broker email ─▶  A1 ──▶ A2 ──────────▶ A3 ─────────▶ A4 ────────▶ A5 ──▶  bound quote
     (PDF)        intake  knowledge-graph  RAG          decision     portal
                    │      eligibility     retrieval    + pricing    fill
                    │         │               │            │
                 Claude    Neo4j Aura    LlamaIndex     rating engine
                 extract   ontology       Cloud         + Claude rationale
```

One `BindIQState` object flows through every node. Each agent reads the previous agents' outputs and writes its own slice — **no external message bus, no per-agent state.** Simple to trace, simple to test.

| # | Agent | Role | Backend |
|---|-------|------|---------|
| 1 | **Intake** | Poll inbox, extract PDF, normalize prose → structured record | Claude + pdfplumber |
| 2 | **Knowledge Graph** ★ | Write submission to ontology, run eligibility rules | **Neo4j Aura** |
| 3 | **RAG** ★ | Retrieve pricing & binding rules from policy corpus | **LlamaIndex Cloud** |
| 4 | **Decision** ★ | Deterministic rating + multi-carrier placement + LLM rationale | rating engine + **Claude** |
| 5 | Portal | Fill carrier quote portals, capture confirmations | Playwright |

★ = the analytical core.

---

## See it work

### ① Knowledge Graph — reasoning lives in the ontology, not a prompt

Carrier appetite is modeled as **first-class graph edges** — `WRITES`, `HAS_APPETITE`, `DECLINES` — so eligibility is a graph query, not a guess. Submissions link to the coverages they request and the carriers they match.

<div align="center">
<img src="assets/knowledge_graph.png" width="820" alt="Neo4j knowledge graph: carriers, coverages, risk classes, submissions and their relationships"/>
<br>
<sub><b>Teal</b> = carriers · <b>pink</b> = coverages · <b>purple</b> = risk classes (NAICS prefixes) · <b>orange</b> = submissions.
Read it directly: Ironclad <code>WRITES</code> general_liability + workers_comp, <code>HAS_APPETITE</code> for 236/238/8111, <code>DECLINES</code> 7225 — so Copperpot Bistro (7225) routes to Summit instead.</sub>
</div>

### ② RAG — cloud vector retrieval over carrier rules

The graph says *which* carriers are eligible. RAG supplies the *details* the graph doesn't encode: pricing formulas, binding-authority thresholds, multi-carrier placement guidance — retrieved on demand from a managed LlamaIndex Cloud index.

<div align="center">
<img src="assets/rag_retrieval.png" width="820" alt="LlamaIndex Cloud retrieval returning ranked policy passages with relevance scores"/>
<br>
<sub>Semantic retrieval ranks the right carrier document per query — restaurant → Summit (0.83), contractor workers-comp → Ironclad (0.76), "automatically bound" → the underwriting-rules doc (0.89).</sub>
</div>

### ③ Decision — Claude reasons over graph + RAG, and it's auditable

A deterministic rating engine computes premiums; Claude writes the rationale grounded in the retrieved rules. When no single carrier writes all requested coverages, the decision agent **splits lines across carriers** rather than declining.

<div align="center">

`SUB-1003 · Harbor Point Dental` &nbsp;→&nbsp; ![status](https://img.shields.io/badge/BOUND-brightgreen?style=for-the-badge) ![premium](https://img.shields.io/badge/total-%2416%2C964.75-2ea44f?style=for-the-badge)

</div>

```console
$ python run.py SUB-1003

  [A1 intake]           parsed 'Harbor Point Dental' (dental, NAICS 621210, 3 coverages, 1 prior claim)
  [A2 knowledge-graph]  2 carriers pass all appetite rules: Summit Specialty, Beacon Professional
  [A3 rag]              retrieved 4 passages from 4 policy docs (targeting the 2 eligible carriers)
  [A4 decision]         outcome=BIND · 2 placements · total $16,964.75

  MATCHED CARRIERS
    ✓ Summit Specialty       writes general_liability, property   (does not write professional_liability)
    ✓ Beacon Professional    writes general_liability, professional_liability, property

  PLACEMENT & PRICING
    → Summit Specialty       general_liability, property          $3,524.75
    → Beacon Professional    professional_liability              $13,440.00
    ───────────────────────────────────────────────────────────────────────
      TOTAL                                                      $16,964.75

  ✓ BOUND — all coverages placed, no gaps
```

> **Claude's rationale** *(generated live, grounded in the retrieved rules):*
> This submission is approved to bind with Summit Specialty providing general liability and property coverage at \$3,524.75 and Beacon Professional providing professional liability at \$13,440.00. The placement is consistent with binding authority under the general underwriting rules, as the risk falls within each carrier's stated appetite — Summit Specialty accepts small-to-mid commercial risks in the Northeast, while Beacon Professional focuses on professional liability coverage. All requested coverages have been placed with no gaps in protection.

<div align="center">
<sub>Harbor Point Dental needs GL + property + professional liability. No single carrier writes all three, so BindIQ places GL/property with Summit and professional liability with Beacon — <b>multi-carrier placement</b>, with Claude citing the exact policy sources.</sub>
</div>

---

## Quick start

```bash
pip install -r requirements.txt
python data/generate.py          # synthetic broker PDFs + carrier policy corpus
python run.py                    # process all submissions
python run.py SUB-1003           # one submission (the multi-carrier case)
python -m pytest tests/ -q       # tests — offline, CI-safe
```

**Runs anywhere.** With no keys set, the pipeline runs end-to-end on deterministic offline substitutes (BM25 for retrieval, networkx for the graph, a stub for the LLM). Add credentials to `.env` to activate the production adapters — nothing else changes.

```bash
cp .env.example .env    # then fill in the keys you have
```

| Adapter | Env vars | Falls back to |
|---------|----------|---------------|
| Claude | `ANTHROPIC_API_KEY` | deterministic stub |
| Neo4j Aura | `NEO4J_URI` · `NEO4J_USER` · `NEO4J_PASSWORD` | networkx (in-memory) |
| LlamaIndex Cloud | `LLAMA_CLOUD_API_KEY` · `LLAMA_CLOUD_INDEX` | BM25 lexical |
| Playwright | `USE_PLAYWRIGHT=1` | simulated portal |

Each adapter falls back **independently** — turn on real Neo4j while keeping offline RAG, etc.

### Reproduce the three views above

```bash
python scripts/export_graph.py         # load Neo4j Aura, then MATCH (n)-[r]->(m) RETURN n,r,m
python scripts/upload_llamacloud.py    # create the cloud index (run once)
python scripts/rag_demo.py             # ranked retrieval with scores
python run.py SUB-1003                 # the Claude decision
```

---

## Design decisions worth defending

- **Graph for eligibility, not prose.** Carrier appetite is queryable and explainable, not buried in a prompt. Eligibility is reproducible across runs.
- **Deterministic money math.** Premiums come from a rating engine whose parameters trace back to retrievable policy text — the LLM never invents a number.
- **Multi-carrier placement.** Real placement splits coverage across specialists; BindIQ does too, instead of declining a partially-coverable risk.
- **Shared state, not message passing.** One TypedDict threads through the graph — the simplest thing that gives every agent the full context.
- **Runs with or without infrastructure.** Production adapters and lightweight offline substitutes sit behind one interface each, so the system is demonstrable anywhere and still ships the real Neo4j / LlamaCloud / Claude integration code.

---

## Project layout

```
bindiq/
├── run.py                    # entry point — polls inbox, runs the graph
├── graph.py                  # LangGraph StateGraph wiring (6 agents, shared state)
├── state.py                  # BindIQState — the shared memory schema
├── agents/                   # a1_intake · a2_knowledge_graph · a3_rag · a4_decision · a5_portal
├── kg/graph.py               # ontology + Neo4j / networkx adapters
├── rag/retriever.py          # LlamaIndex Cloud / local / BM25 adapters
├── utils/llm.py              # Claude client + offline stub
├── data/generate.py          # synthetic submission PDFs + policy corpus
├── scripts/                  # export_graph · upload_llamacloud · rag_demo
└── tests/                    # offline, CI-safe
```

<div align="center">
<br>
<sub>Built by <b>Yeshwanth Satheesh</b> · <a href="https://github.com/Yeshwanth-git-tech">GitHub</a></sub>
</div>