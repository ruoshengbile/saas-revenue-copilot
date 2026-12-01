# 10-Minute Interview Walkthrough

## 0:00–1:00 — Problem and scope

This is a SaaS revenue and retention copilot over an 8-table synthetic database.
It answers data questions, forecasts MRR, detects churn anomalies and attributes
MRR changes. The goal was not a generic chatbot; it was a constrained analytics
agent with safe SQL and explainable analysis.

## 1:00–3:00 — Architecture

Walk through [ARCHITECTURE.md](ARCHITECTURE.md):

- Streamlit consumes NDJSON from FastAPI.
- FastAPI owns Checkpointer, memory and trace lifecycle.
- Main Agent routes to Text2SQL or `data_analysis`.
- Analysis is deterministic; the LLM is used where planning or SQL generation
  benefits from language understanding.

## 3:00–5:00 — Text2SQL and safety

Explain:

- schema/catalog context injection;
- read-only SQL guard;
- bounded repair loop;
- provider error separation;
- audit correlation fields;
- semantic evaluation as the primary metric.

Demo the MRR query and generated SQL.

## 5:00–7:00 — Analysis workflows

Demo:

1. MA6 forecast and time-ordered backtest.
2. APAC churn anomaly with robust MAD and duration scoring.
3. MRR drop attribution with additivity and positive offsets.

Emphasize that these are deterministic and testable rather than LLM guesses.

## 7:00–8:30 — Production-aware boundaries

Discuss:

- HTTPS/API boundary and credentials;
- `thread_id` Checkpoint recovery;
- context compaction;
- user-scoped long-term memory;
- per-thread locks;
- request ID correlation across trace, audit and history.

## 8:30–9:30 — Evaluation

State:

- 30 Gold questions;
- semantic result matching;
- 136 automated tests;
- runtime contract verification for SQL and analysis evidence;
- ordered multi-analysis, regional anomaly scan, registered data sources and
  optional pgvector retrieval contracts;
- 12 dangerous SQL cases;
- 3 controlled failure categories;
- real DeepSeek previously reached 30/30 semantic match.

Clarify that fixture evaluation validates regression, not real-model quality.

## 9:30–10:00 — Tradeoffs

Be explicit:

- deterministic router is reproducible but less flexible than an LLM router;
- lexical memory is simple but not vector retrieval;
- local JSON observability is suitable for the MVP, not large-scale production;
- auth, tenant isolation and production secret management remain hardening work.
