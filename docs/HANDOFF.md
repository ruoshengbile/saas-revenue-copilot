# Project Handoff

## Canonical path

`C:\Users\miro\Desktop\saas-revenue-copilot`

## Current stage

- B1: SaaS data foundation — complete.
- B2: Text2SQL agent — complete.
- B3: SQL reliability, safety, review, and audit — implemented and tested.
- B4: analysis subagent — complete.
  - B4.1 MRR forecasting — complete.
  - B4.2 churn anomaly detection — complete.
  - B4.3 MRR drop attribution — complete.
  - B4.4 data_analysis tool and main-agent routing — complete.
- B5: API, UI, streaming, context and memory — complete.
  - B5.1 streaming event contract — complete.
  - B5.2 FastAPI and checkpoint resume — complete.
  - B5.3 Streamlit UI — complete.
  - B5.4 conversation context compaction — complete.
  - B5.5 explicit long-term memory — complete.
- B6: evaluation and observability — complete.
  - B6.1 evaluation harness and RunLedger — complete.
  - B6.2 tracing, Human Review and failure analysis — complete.
- B7: deployment and portfolio package — complete.
- B8: production hardening — complete.
  - B8.1 authentication, SQL access and PII audit — complete.
  - B8.2 cache, read-only DB and model resilience — complete.
  - B8.3 rate limits, runtime metrics and PostgreSQL plan — complete.
- B9: advanced capabilities — complete.
  - B9.1 ordered multi-analysis and multi-turn analysis continuation — complete.
  - B9.2 MCP and multi-source adapters — complete.
  - B9.3 richer analysis workflows and optional pgvector retrieval — complete.
- B10: final portfolio and interview package — complete.
  - B10.1 technical blog draft — complete; publication decision pending.
  - B10.2 architecture evolution and ADRs — complete.
  - B10.3 failure retrospective — complete.
  - B10.4 mock interview — complete.
  - B10.5 final project resumes and portfolio package — complete.
  - B10.6 open-source release decision — complete; public release deferred.
- Post-B10: deterministic runtime result verification — complete.

## Conversation knowledge summary

### Agent foundations learned

- LangGraph state is a typed shared contract; nodes return partial updates.
- `MessagesState` supplies `messages`; custom reducers control accumulation.
- Tools return `ToolMessage`; each tool call id must have a matching result.
- Conditional edges select one path; `Send` creates dynamic parallel work.
- `interrupt()` pauses a graph; resumption requires the same checkpointer thread.
- Subgraphs can be nodes or tools; the project wraps SQL/analysis graphs as tools.
- `config` carries thread, callbacks, metadata and checkpoint namespace.
- Streaming has `updates` (node state changes), `messages` (tokens), and
  subgraph namespaces.

### OpenChatBI architecture learned

- Main agent graph: `llm_node`, `use_tool`, `ask_human`.
- Text2SQL subgraph: extraction, schema linking, SQL generation, execution,
  scoring, confidence gate, visualization.
- Catalog: business metadata, SQL examples, table-selection examples and
  metric/field descriptions.
- Analysis subagent: forecast, anomaly detection, attribution and Python.
- Evaluation/observability: RunLedger replay, LLM Judge, audit, tracing and
  metrics.

### Project decisions learned

- Keep deterministic flows deterministic; use the LLM for planning/explanation.
- Use semantic result matching rather than exact result shape for evaluation.
- Put safety in code, not only in prompts.
- Repair SQL by feeding the database error back to the planner, with a budget.
- Treat LLM provider failures separately from SQL execution failures.
- Keep durable project state in files, not in chat history.

## What is implemented

### Data

- `data/generate_saas_data.py`
- 8 tables, 24 months, deterministic seed.
- `data/saas.db`
- `data/raw/*.csv`

### Catalog and metrics

- `catalog/table_info.yaml`
- `catalog/table_columns.csv`
- `catalog/table_spec_columns.csv`
- `catalog/common_columns.csv`
- `catalog/sql_example.yaml`
- `catalog/table_selection_example.csv`
- `catalog/metrics.yaml`

Metrics:

- MRR
- ARR
- customer churn rate
- MRR churn rate
- NRR

### Agent

- `agent/llm_planner.py`
  - DeepSeek/OpenAI-compatible planner.
  - Catalog + metric context injection.
  - JSON plan: reasoning, tables, sql.
  - Provider retry/backoff and graceful failure.
  - `repair()` for execution-error feedback.
- `agent/minimal_text2sql.py`
  - LangGraph: extract -> select -> generate -> confidence_gate -> execute.
  - Repair loop: execute failure -> repair_sql -> generate -> execute.
  - Max repair count: 2.
- `agent/sql_guard.py`
  - Read-only SQL validation.
  - Blocks DDL/DML, PRAGMA, ATTACH/DETACH, VACUUM, multiple statements.
- `agent/sql_errors.py`
  - Error categories and recovery strategies.
- `agent/confidence.py`
  - Rule-based confidence checks.
- `agent/audit.py`
  - JSONL SQL audit.
- `agent/llm_text2sql.py`
  - Real-model CLI and semantic evaluator.
  - `--review` CLI review gate.

### Evaluation

- `evals/gold_questions.yaml`: 30 questions.
- `evals/validate_gold_questions.py`
- `evals/dangerous_sql_cases.yaml`
- `evals/validate_sql_guard.py`

### B4.1 forecasting

- `agent/analysis/forecast.py`
- Baselines: naive last, MA3, MA6, linear trend.
- Time-ordered 21/3 holdout.
- Current selected method: MA6.
- 3-month forecast: 2026-10..2026-12 at 213019.83.

### B4.2 churn anomaly detection

- `agent/analysis/anomaly.py`
- Loads sparse APAC churn counts from SQLite.
- Builds daily/monthly gap-free series in Python and fills count gaps with 0.
- Uses rolling median/MAD with a count-safe noise floor.
- Adds a capped duration boost to the base score while preserving raw evidence.
- Returns score, severity, direction, affected period, evidence and source
  windows.
- Compares results with rolling mean + 3 sigma without using it as the primary
  decision.
- Detects 2026-07 APAC at 7 events, z=7.00, score=1.0, Critical.
- `evals/analysis_cases.yaml`
- `evals/validate_analysis_cases.py`
- `docs/B4_2_REPORT.md`

### B4.3 MRR drop attribution

- `agent/analysis/attribution.py`
- Compares active-subscription MRR snapshots.
- Attributes the 2026-09 drop by plan, region and sales rep.
- Reconciles every dimension to the same net change.
- Returns ranked dimensions, root-cause coverage, positive offsets, source SQL
  and data windows.
- Finds Enterprise as the primary plan driver: -29,446 from a -30,020 net drop.
- `evals/analysis_cases.yaml`
- `tests/test_attribution.py`
- `docs/B4_3_REPORT.md`

### B4.4 data analysis tool and routing

- `agent/analysis/data_analysis.py`
- `agent/main_agent.py`
- One structured tool for forecast, anomaly and attribution.
- LangGraph main agent with `text2sql`, `data_analysis` and `unsupported`
  routes.
- Deterministic, reproducible intent routing for the MVP.
- Lazy Text2SQL provider initialization.
- Structured tool and graph failure paths.
- `evals/routing_cases.yaml`
- `evals/validate_agent_routing.py`
- `docs/B4_4_REPORT.md`

### B5.1 streaming event contract

- `agent/streaming.py`
- Stable event envelope with `thread_id` and contiguous `sequence`.
- Events: route, step, sql, rows, analysis, verification, error and final.
- NDJSON serializer for the upcoming FastAPI endpoint.
- Error paths always terminate with final after an error event.
- `evals/streaming_cases.yaml`
- `evals/validate_streaming_cases.py`
- `docs/B5_1_REPORT.md`

### B5.2 FastAPI and checkpoint resume

- `api/app.py`
- FastAPI endpoints: health, chat stream and thread history.
- SQLite Checkpointer owned by the app lifespan.
- Additive conversation history in the main graph.
- Same-thread write lock prevents concurrent state races.
- `thread_id` may be supplied or generated and returned in a response header.
- History survives app recreation using the same checkpoint database.
- `tests/test_api.py`
- `docs/B5_2_REPORT.md`

### B5.3 Streamlit UI

- `ui/app.py`
- `ui/api_client.py`
- `ui/charts.py`
- NDJSON streaming from FastAPI into ordered chat evidence.
- SQL and result table display.
- Forecast, anomaly and attribution Plotly charts.
- Thread history reload through the API.
- Page remains usable when the API is offline.
- `tests/test_ui_client.py`
- `tests/test_ui_charts.py`
- `tests/test_ui_app.py`
- `docs/B5_3_REPORT.md`

### B5.4 conversation context compaction

- `agent/context.py`
- Full checkpoint history plus bounded derived planner context.
- Deterministic summary, recent-turn retention and hard truncation.
- Follow-up effective question resolution.
- Current-question dates and horizons take precedence over prior context.
- History API exposes compaction metadata.
- `tests/test_context.py`
- `docs/B5_4_REPORT.md`

### B5.5 explicit long-term memory

- `agent/memory.py`
- User-scoped SQLite Store memory with add/list/delete.
- Lexical relevance recall and bounded context injection.
- Checkpoint history and long-term memory remain separate.
- API memory endpoints and Streamlit sidebar controls.
- `tests/test_memory.py`
- `docs/B5_5_REPORT.md`

### B6.1 evaluation harness and RunLedger

- `agent/observability.py`
- `evals/run_evaluation.py`
- Per-case JSONL ledger and summarized JSON.
- Execution accuracy, semantic match, strict diagnostic, latency, retries,
  token/cost accounting and failure taxonomy.
- Baseline regression comparison.
- Real-model token usage captured from provider response metadata.
- `evals/suite.yaml`
- `evals/baselines/fixture_30.json`
- `docs/B6_1_REPORT.md`

### B6.2 tracing, Human Review and failure analysis

- `agent/tracing.py`
- `agent/review.py`
- Request/thread/user correlation across stream events, history and SQL audit.
- Per-thread trace API with payload reduction.
- Human review packet and decision ledger.
- Three controlled failure cases with root causes and remediation.
- `evals/failure_cases.yaml`
- `evals/run_failure_cases.py`
- `evals/review_analysis.py`
- `docs/B6_2_REPORT.md`
- `docs/B6_REPORT.md`

### B7 deployment and portfolio package

- Local one-command launcher and Docker Compose deployment.
- Architecture SVG and Mermaid diagrams.
- Reproducible six-frame portfolio GIF.
- Demo script, 10-minute interview walkthrough and quantified resume bullets.
- Portfolio package index and B7 report.
- `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`
- `assets/demo-overview.gif`, `assets/architecture.svg`
- `scripts/generate_demo_gif.py`
- `docs/ARCHITECTURE.md`
- `docs/DEMO_SCRIPT.md`
- `docs/INTERVIEW_WALKTHROUGH.md`
- `docs/RESUME_BULLETS.md`
- `drafts/b10/PORTFOLIO_PACKAGE.md`
- `docs/B7_REPORT.md`

### B8.1 authentication, SQL access and PII audit

- Bearer token identity and YAML-based user policies.
- SQLite AST validation with `sqlglot`.
- Table/column allowlists and APAC region row filtering.
- Identity-bound memory and checkpoint thread access.
- Analysis table/region restriction.
- Masked SQL/error audit with bounded rotation.
- `agent/auth.py`
- `agent/sql_access.py`
- `catalog/access_policy.yaml`
- `docs/B8_1_REPORT.md`

### B8.2 cache, read-only DB and model resilience

Status: accepted complete.

- TTL/LRU deterministic analysis cache.
- Cache keys include database fingerprint and exclude explanatory reasoning.
- Physical SQLite read-only connections for analytics.
- Primary/fallback planner routing with circuit breaker.
- Configurable failure threshold, recovery window and fallback provider.
- Actual planner route included in SQL events.
- `agent/cache.py`
- `agent/db.py`
- `agent/resilience.py`
- `docs/B8_2_REPORT.md`

### B8.3 production readiness

- Per-user in-process token-bucket rate limiting.
- Runtime metrics endpoint for cache and storage status.
- Production environment validation.
- PostgreSQL/pgvector schema and migration runbook.
- Explicit separation between verified SQLite runtime and planned PostgreSQL path.
- `agent/rate_limit.py`
- `agent/production_config.py`
- `scripts/validate_production_config.py`
- `docs/postgres/pgvector_schema.sql`
- `docs/POSTGRES_PGVECTOR.md`
- `docs/B8_3_REPORT.md`

### B9.1 multi-analysis and continuation

- Main-agent routing now produces ordered `analysis_requests`.
- The execution node authorizes and runs each action independently.
- Aggregate turn status is `success`, `partial_success` or `error`.
- A failure does not discard successful analysis evidence.
- NDJSON emits one `analysis` event per successful completed action.
- Turn history records every action, status, error and normalized request.
- Duplicate actions in one prompt are removed before execution.
- Focused multi-analysis and multi-turn continuation tests pass.
- `docs/B9_1_REPORT.md`

### B9.2 MCP and multi-source adapters

- Registry-backed SQLite and CSV data sources.
- Prompt-selected registered source ids, never arbitrary paths.
- Per-user `allowed_sources` policy.
- API source list and inventory endpoints.
- Allowlisted MCP discovery with timeout, prefixing and structured failures.
- MCP disabled by default; no production server is claimed.
- `agent/data_sources.py`
- `agent/mcp_tools.py`
- `catalog/data_sources.yaml`
- `catalog/mcp_servers.yaml`
- `docs/B9_2_REPORT.md`

### B9.3 richer analysis and pgvector

- Ranked multi-region churn anomaly scan.
- Region policy restricts scan scope rather than leaking other regions.
- Supporting churn-reason evidence in MRR attribution.
- Dedicated regional anomaly chart and rendering of every analysis chart.
- Optional user-scoped pgvector adapter with injected-connection tests.
- `agent/pgvector_memory.py`
- `docs/B9_3_REPORT.md`
- `docs/B9_REPORT.md`

### B10.1 technical blog

- `drafts/b10/B10_1_TECHNICAL_BLOG.md`
- Publishable Chinese narrative covering the business problem, architecture,
  Text2SQL reliability, authorization, ordered multi-analysis, optional
  MCP/pgvector boundaries, evaluation, failure cases and reproducible commands.
- Uses the verified architecture figure and keeps all runtime and non-claim
  boundaries for the local SQLite implementation explicit.
- Kept outside the public `docs/` and portfolio indexes until the publication
  decision is made.

### B10.2 architecture evolution

- `drafts/b10/B10_2_ARCHITECTURE_EVOLUTION.md`
- B1-B9 evolution timeline with problems, alternatives, selected designs,
  tradeoffs, technical debt and upgrade triggers.
- Six ADR-style decisions covering deterministic routing, semantic matching,
  read-only SQL plus AST policy, partial success, source registry and
  default-off optional integrations.

### B10.3 failure retrospective

- `drafts/b10/B10_3_FAILURE_RETROSPECTIVE.md`
- Consistent RCA table for semantic mismatch, bounded repair, provider
  failures, partial analysis failures, authorization, MCP discovery and
  pgvector cross-user risk.
- One-minute explanations for at least three failures.

### B10.4 mock interview

- `drafts/b10/B10_4_MOCK_INTERVIEW.md`
- Three-minute introduction and ten-minute demonstration.
- Twenty evidence-backed questions, a multi-analysis whiteboard flow, focused
  security/cache/failure answers and a quantified free-orchestration tradeoff.

### B10.5 final resume and portfolio

- `drafts/b10/RESUME_PROJECT_CN.md`
- `drafts/b10/RESUME_PROJECT_EN.md`
- `docs/RESUME_BULLETS.md`
- `docs/RESUME_PROJECT_EXPERIENCE.md`
- `drafts/b10/PROJECT_NARRATIVES.md`
- `drafts/b10/PORTFOLIO_LANDING.md`
- `drafts/b10/PORTFOLIO_PACKAGE.md`
- `docs/B10_REPORT.md`

### B10.6 open-source release decision

- `docs/B10_6_OPEN_SOURCE_DECISION.md`
- `CONTRIBUTING.md`
- `SECURITY.md`
- `.github/workflows/ci.yml`
- Public release is deferred. No license has been selected and no public remote
  has been created.
- Drafts, local agent state and runtime databases are excluded from default
  commit and Docker build scope.

### Runtime result verification

- `agent/verification.py`
- `agent/main_agent.py`
- `agent/streaming.py`
- `ui/app.py`
- `tests/test_verification.py`
- `docs/RUNTIME_VERIFICATION.md`
- Adds `verify_result` between tool execution and `record_turn`.
- Emits `verification` events and stores checks in turn history.
- Uses `contract_consistent`, `needs_review`, `inconsistent` and
  `not_applicable`; `verified` remains reserved for independent truth checks.
- Checks SQL formula/shape/grouping/time contracts and analysis horizon,
  evidence and reconciliation invariants without mutating results.

## Verified status

```text
fake Gold baseline: 30/30
real DeepSeek semantic result match: 30/30 confirmed
unit and integration tests: 135/135
direct analysis cases: 5/5
agent routing cases: 6/6
streaming cases: 6/6
dangerous SQL cases: 12/12
catalog: 8 tables, 43 columns, 5 metrics
source function docstrings: 307/307
verification tests: 8/8
```

B1 through B10 plus runtime result verification are complete. The technical
blog remains an unpublished draft, and the open-source release gate is
explicitly deferred.

## Commands

```powershell
cd C:\Users\miro\Desktop\saas-revenue-copilot

python data\generate_saas_data.py
python catalog\validate_catalog.py
python evals\validate_gold_questions.py
python evals\validate_sql_guard.py
python -m unittest discover -s tests -v
python -m unittest tests.test_context tests.test_main_agent -v
python -m unittest tests.test_memory -v
python -m evals.run_evaluation --mode fixture
python -m evals.run_failure_cases
python -m evals.review_analysis --prepare
docker compose config

python -m agent.minimal_text2sql --eval
python -m agent.llm_text2sql --eval
python -m agent.llm_text2sql --review "Show monthly MRR by plan"
python -m agent.analysis.forecast --horizon 3
python -m agent.analysis.anomaly --report
python -m agent.analysis.anomaly --scan-regions --report
python -m agent.analysis.attribution --report
python -m unittest tests.test_data_sources tests.test_mcp_tools tests.test_pgvector_memory -v
python evals\validate_analysis_cases.py
python evals\validate_agent_routing.py
python evals\validate_streaming_cases.py
python -m unittest tests.test_verification -v
python -m agent.main_agent "Forecast MRR for the next 3 months"
uvicorn api.app:app --reload
streamlit run ui/app.py
powershell -ExecutionPolicy Bypass -File scripts\run_dev.ps1
```

## Environment

- Windows PowerShell.
- Python 3.13 (Anaconda base).
- `langgraph`, `langchain-openai`, `PyYAML`, `python-dotenv` available.
- `.env` loads DeepSeek settings; never commit it.
- External API calls may be blocked in the Codex sandbox; run the real-model
  evaluation in a normal terminal if needed.

## Known limitations

- Confidence gate is rule-based, not an LLM judge.
- Runtime verification proves available contracts, not independent business
  truth; `verified` remains reserved.
- Audit is local JSONL.
- Rate limiting is process-local; multi-worker deployments need shared storage.
- PostgreSQL/pgvector is documented as an optional migration, not deployed.
- MCP discovery is implemented but no production MCP server is enabled.
- External MCP tools are not yet routed through the free-form main-agent loop.
- Regional scans are sequential and currently limited to churn event counts.
- The B10.1 technical blog is intentionally excluded from public indexes pending
  an owner publication decision.
- Public open-source release is deferred and no license has been selected.
- Main project and metadata are outside the Codex workspace write root; some
  operations may require approval.

## Full roadmap: B4-B10

The project uses two parallel tracks:

```text
OpenChatBI reference study
        +
SaaS Revenue Copilot implementation
```

For each stage, read the reference module first, extract the state/tool
contract, then implement the smallest useful version in this project.

### B4: Analysis subagent

Own-project deliverables:

1. MRR trend forecasting.
2. Churn anomaly detection.
3. MRR drop attribution by plan / region / sales rep.
4. A `data_analysis` tool usable by the main agent.
5. Evaluation cases for analysis outputs.

OpenChatBI reference:

- `openchatbi/analysis/agent.py`
- `openchatbi/analysis/anomaly_detection.py`
- `openchatbi/analysis/adtributor.py`
- `openchatbi/tool/timeseries_forecast.py`
- `openchatbi/tool/anomaly_detection.py`
- `openchatbi/tool/adtributor_tool.py`
- `openchatbi/prompts/data_analysis_prompt.md`

Acceptance:

- MRR forecast returns a 3-month series.
- APAC July churn anomaly is detected.
- 2026-09 MRR drop is attributed to plan/region dimensions.
- Results are traceable to SQL/data windows.

#### B4.2 immediate task

Implement churn anomaly detection:

1. Load APAC daily churn counts or monthly churn/MRR from SQLite.
2. Build a continuous series, including zero-churn periods.
3. Implement a robust deviation score (MAD or forecast-residual based).
4. Return score, severity, affected period and reasons.
5. Validate that 2026-07 APAC is flagged.
6. Compare against a simple baseline such as rolling mean + 3 sigma.

OpenChatBI study questions for B4.2:

- What is the anomaly input contract?
- Why is the last N points evaluated separately from history?
- How does MAD estimate noise?
- Why are direction, volume, frequency and duration included?
- Why is a service-unavailable path important?

### B5: API, UI, streaming, context and memory

Own-project deliverables:

1. FastAPI endpoint for streaming answers.
2. SSE or NDJSON event contract.
3. Simple Streamlit or Next.js UI.
4. Conversation checkpointer.
5. Context compression and summary.
6. Optional long-term user memory.

OpenChatBI reference:

- `openchatbi/streaming.py`
- `openchatbi/context_manager.py`
- `openchatbi/context_config.py`
- `openchatbi/tool/memory.py`
- `openchatbi/memory_config.py`
- `sample_api/async_api.py`
- `sample_ui/async_graph_manager.py`
- `sample_ui/history_loader.py`
- `sample_ui/plotly_utils.py`

Acceptance:

- UI shows SQL, result table, chart and intermediate steps.
- A completed turn can be resumed from a thread.
- Long conversations do not overflow the context window.

### B6: Evaluation and observability

Own-project deliverables:

1. 30–50 Gold Questions.
2. Execution accuracy.
3. Semantic result match.
4. LLM-as-Judge or human review.
5. Tool-call and SQL audit.
6. Token, latency, retry and cost metrics.
7. Failure taxonomy report.

OpenChatBI reference:

- `tests/`
- `tests/eval/`
- `evals/runledger/`
- `evals/judge/`
- `openchatbi/observability/audit.py`
- `openchatbi/observability/callbacks.py`
- `openchatbi/observability/metrics.py`
- `openchatbi/observability/tracing.py`

Acceptance:

- A repeatable evaluation command exists.
- Report includes pass rate, failure categories, latency and cost.
- At least 3 failure cases are analyzed.

### B7: Deployment and portfolio package

Own-project deliverables:

1. Docker or local deployment guide.
2. README with architecture and evaluation results.
3. Demo video/GIF.
4. Architecture diagram.
5. Resume bullets.
6. 10-minute interview walkthrough.

OpenChatBI reference:

- `README.md`
- `Dockerfile.python-executor`
- `docs/`
- `.github/workflows/`
- `sample_ui/`

Acceptance:

- Anyone can install and run from README.
- Demo shows query, SQL, result, chart and one analysis workflow.
- Project can be explained without reading code.

B7 is the **first project graduation line**: a portfolio-ready MVP.

### B8: Production hardening (optional)

Own-project deliverables:

1. Auth and row/column-level permissions.
2. PostgreSQL + pgvector or a production retrieval service.
3. AST-based SQL validation with sqlglot.
4. Read-only database accounts.
5. Caching and model routing.
6. Circuit breaker and fallback provider.
7. Better audit retention and PII masking.

OpenChatBI reference:

- `openchatbi/catalog/store/database.py`
- `openchatbi/catalog/migrate.py`
- `openchatbi/code/`
- `openchatbi/observability/`

### B9: Advanced capabilities (optional)

Own-project deliverables:

1. B9.1: ordered multi-analysis and multi-turn analytical workflows.
2. B9.2: MCP tool integration and multi-source data access.
3. B9.3: richer anomaly/attribution workflows and optional pgvector retrieval.

Status: all B9 deliverables are implemented and verified.

OpenChatBI reference:

- `openchatbi/tool/mcp_tools.py`
- `openchatbi/tool/memory.py`
- `openchatbi/tool/timeseries_forecast.py`
- `openchatbi/analysis/agent.py`

B9.1 decisions:

- Analysis actions are deterministic and executed sequentially in the order
  requested.
- Each action has independent table/region authorization and error isolation.
- The LLM does not calculate analytics or choose a free-form tool plan in this
  simplified MVP.

### B10: Final portfolio and interview package

Own-project deliverables:

1. Technical blog post.
2. Architecture evolution story.
3. Failure-case retrospective.
4. Mock interview.
5. Final resume version.
6. Optional open-source release.

No additional OpenChatBI module is required; this stage focuses on
communication, product framing, and measurable impact.

Status: complete. Blog publication and public open-source release remain
separate owner decisions rather than unfinished engineering work.

## Learning loop for every stage

```text
Read OpenChatBI reference module
→ draw state/tool flow
→ implement simplified version
→ run tests/Gold Questions
→ compare with reference
→ write decisions and limitations
```

Do not read every reference file line by line. Read the interfaces, node
functions, routing logic, and tests first.

## Graduation criteria

### B7 graduation

- Portfolio-ready MVP.
- 30–50 Gold Questions with semantic evaluation.
- Safe SQL execution and repair.
- One working analysis workflow.
- Demo and README.
- Can explain design choices and failures.

### B10 graduation

- Production-aware architecture.
- Repeatable evaluation and observability.
- Clear security and permission story.
- Strong interview narrative.
- Optional open-source or blog release.

## New-thread startup prompt

Copy this into a new Codex conversation:

```text
继续 C:\Users\miro\Desktop\saas-revenue-copilot 的开发。

请先阅读：
- docs/HANDOFF.md
- docs/B3_REPORT.md
- docs/NEW_THREAD_PROMPT.md
- docs/TUTOR_PROMPT.md
- README.md

不要重新讲 B1-B3 的基础内容，也不要重新生成数据。
B10 已完成。先复述当前架构和已知限制，再从实际产品需求进入后续演进。
```

## What not to redo

- Do not regenerate the 8-table dataset unless the schema changes.
- Do not re-explain LangGraph basics unless a question requires it.
- Do not reintroduce exact-column strict matching as the primary metric.
- Do not execute SQL when the planner is unavailable.
- Do not use Gold SQL as a production fallback.
