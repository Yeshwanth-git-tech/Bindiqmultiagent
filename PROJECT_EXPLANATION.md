# BindIQ — Written Project Explanation

**What the agent solves.** Commercial insurance brokers lose days moving a client
from submission to a bound policy. A submission arrives as an unstructured email
with a PDF, and a human has to read it, figure out which carriers have appetite for
that class of business, look up each carrier's pricing and binding rules, key the
data into separate carrier portals, and email the broker back. BindIQ automates that
whole path with six cooperating agents, turning a multi-day manual workflow into a
single automated run while keeping every eligibility and pricing decision auditable.

**Architecture and tools.** The system is built on LangGraph as a six-node
`StateGraph`. All agents share one state object that LangGraph threads through the
graph, so each agent reads the previous agents' outputs and writes its own slice —
no external message bus. Agent 1 (intake) extracts the PDF and uses an LLM to
normalize the broker's prose into a structured record. Agent 2 writes that record
into an ontology-backed knowledge graph (Neo4j in production, networkx offline) where
carrier appetite is modeled as first-class `HAS_APPETITE`, `DECLINES`, and `WRITES`
edges, then runs graph queries to determine per-carrier eligibility. Agent 3 does
retrieval-augmented generation over a corpus of carrier appetite and underwriting
documents (LlamaIndex vector retrieval, with a BM25 lexical retriever as the
zero-dependency fallback) to pull the pricing formulas and binding-authority rules
the graph doesn't encode. Agent 4 is the decision maker: a deterministic rating
engine computes premiums and does greedy multi-carrier placement, and the LLM writes
the natural-language rationale — the model never touches the money math. Agents 5 and
6 handle Playwright portal submission and the quote-to-bind broker email.

**My specific contribution.** [FILL IN — e.g. "I designed and built the full
six-agent LangGraph orchestration and shared-state schema, the Neo4j ontology and
eligibility queries in Agent 2, the hybrid RAG retriever in Agent 3, and the rating
engine plus multi-carrier placement logic in Agent 4. I also built the synthetic data
generator so the pipeline is reproducible end-to-end without proprietary data."]
Adjust to reflect exactly what you owned versus what was shared on the team.

**Challenges and how I solved them.** The core design challenge was keeping
underwriting decisions trustworthy while still using an LLM. My solution was a strict
separation of concerns: eligibility is decided by graph queries and premiums by a
deterministic rating engine whose parameters trace directly back to retrievable
policy text, while the LLM is confined to language tasks (field extraction and
rationale). That makes every dollar figure and accept/decline reproducible and
explainable — important in a regulated domain. A second challenge was the
multi-carrier case: when no single carrier can write all requested coverages, the
decision agent splits lines across carriers (e.g. property to one, professional
liability to a specialist) rather than declining the whole submission, which matches
how real placement works. Finally, I built the whole system to run with either
production adapters or lightweight offline substitutes behind one interface each, so
it's demonstrable anywhere without keys or infrastructure — and still ships the real
Neo4j, LlamaIndex, and Playwright integration code.
