# SaaS Revenue & Retention Copilot

[![CI](https://github.com/ruoshengbile/saas-revenue-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/ruoshengbile/saas-revenue-copilot/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)

A domain-specific Text2SQL and analytics agent for subscription SaaS revenue and
retention. The project focuses on what a SQL-generating demo usually lacks:
semantic evaluation, executable access control, bounded repair, deterministic
analysis, partial-failure handling and reproducible evidence.

The verified runtime uses a deterministic synthetic dataset with 8 business
tables, 24 months of history and 5 semantic metrics. All revenue findings in
this repository are controlled experiment results, not real customer claims.

## Status at a glance

| Area | Verified result |
|---|---|
| Text2SQL | 30/30 Gold Questions with semantic result match |
| Unit and integration tests | 137/137 |
| Analysis cases | 5/5 |
| Routing cases | 6/6 |
| Streaming cases | 6/6 |
| SQL safety | 12/12 dangerous/safe cases |
| Catalog | 8 tables, 43 columns, 5 metrics |
| Deployment | Local launcher verified; Compose config validated |

Key controlled results:

```text
MRR forecast: MA6, backtest MAPE 6.94%, 2026-10 through 2026-12
Churn anomaly: APAC 2026-07, 7 events, Critical
MRR change: -30,020 from 2026-08-31 to 2026-09-30
Enterprise contribution: -29,446, 98.1% coverage
```

## Quickstart

Prerequisites:

- Python 3.13
- PowerShell on Windows
- A DeepSeek-compatible API key for live Text2SQL

Clone the public repository:

```powershell
git clone https://github.com/ruoshengbile/saas-revenue-copilot.git
cd saas-revenue-copilot
```

Install and start:

```powershell
python -m pip install -r requirements.txt

if (-not (Test-Path data\saas.db)) {
    python data\generate_saas_data.py
}

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
}

powershell -ExecutionPolicy Bypass -File scripts\run_dev.ps1
```

Open:

```text
UI:       http://127.0.0.1:8501
API:      http://127.0.0.1:8000
API docs: http://127.0.0.1:8000/docs
```

The launcher starts FastAPI, waits for `/health`, starts Streamlit and stops the
API when the UI exits. Analysis routes work without an LLM provider. A live
Text2SQL route requires `DEEPSEEK_API_KEY`; when the provider is unavailable,
the request fails explicitly instead of executing Gold SQL.

Optional Docker startup:

```powershell
docker compose up --build
```

Docker Desktop must be running. The Compose configuration is validated, but the
image build has not been executed in the verified local environment.

## What the agent can do

- Answer ordinary data questions through a catalog-grounded Text2SQL subgraph.
- Run four deterministic analysis actions:
  - MRR forecast;
  - single-region churn anomaly detection;
  - cross-region churn anomaly scan;
  - MRR drop/rise attribution by plan, region or sales representative.
- Execute multiple analysis actions in the order requested.
- Preserve successful evidence when another action fails.
- Continue failed actions from a later conversation turn.
- Stream route, SQL, rows, analysis, verification, error and final events as
  NDJSON.
- Restore conversation history by `thread_id`.
- Recall bounded user preferences by `user_id`.
- Correlate stream events, SQL audit and per-thread traces with a request ID.
- Resolve data sources through a registry instead of accepting arbitrary paths
  or DSNs.
- Verify tool results against deterministic contracts before recording a turn.

## Architecture

The main architecture is maintained as Mermaid so it can evolve with the code:

```mermaid
flowchart LR
    UI[Streamlit UI] -->|NDJSON + thread_id| API[FastAPI]
    API --> AUTH[Bearer identity + rate limit]
    AUTH --> AGENT[Main Agent]

    API --> CHECKPOINT[(Conversation Checkpoint)]
    API --> MEMORY[(User Long-Term Memory)]
    API --> TRACE[(Trace + SQL Audit)]

    AGENT --> SQL[Text2SQL Graph]
    AGENT --> ANALYZE[data_analysis Tool]

    SQL --> LLM[DeepSeek-compatible Planner]
    SQL --> REGISTRY[Data Source Registry]
    ANALYZE --> REGISTRY
    SQL --> VERIFY[Runtime Result Verifier]
    ANALYZE --> VERIFY
    REGISTRY --> DB[(Read-only SaaS SQLite)]
    REGISTRY --> CSV[(CSV Inventory)]

    subgraph Optional["Optional boundaries; not deployed by default"]
        MCP[Allowlisted MCP discovery]
        PGV[User-scoped pgvector adapter]
    end
```

The main design boundaries are:

| Concern | Owner | Boundary |
|---|---|---|
| Routing and turn state | Main Agent | Chooses Text2SQL, analysis or unsupported |
| SQL generation and safety | Text2SQL graph | Read-only SQL, AST policy, bounded repair |
| Analysis calculations | `data_analysis` | Deterministic Python, no LLM required |
| Result verification | Runtime verifier | Contract checks without mutating evidence |
| Source resolution | Data source registry | Only configured `source_id` values |
| Conversation truth | SQLite Checkpointer | Scoped to `thread_id` |
| Cross-thread preferences | SQLite memory store | Scoped to `user_id` |
| Diagnostics | Trace and SQL audit | Request-correlated, payload-reduced |

See [Architecture](docs/ARCHITECTURE.md) for the component and request-sequence
diagrams.

## Agent graphs

### Main Agent

```mermaid
flowchart TD
    START([START]) --> ROUTE[route_request]
    ROUTE -->|data_analysis| ANALYSIS[data_analysis<br/>ordered actions]
    ROUTE -->|text2sql| SQL[text2sql]
    ROUTE -->|unsupported| CLARIFY[unsupported]

    ANALYSIS --> VERIFY[verify_result]
    SQL --> VERIFY
    CLARIFY --> VERIFY
    VERIFY --> RECORD[record_turn]
    RECORD --> END([END])
```

`route_request` builds bounded conversation context, resolves follow-ups and
classifies the request. Analysis routes may contain an ordered
`analysis_requests` list. Each action is authorized and executed independently;
tool evidence is verified against deterministic contracts, and the turn is then
recorded under the active `thread_id`.

### Text2SQL subgraph

```mermaid
flowchart TD
    START([START]) --> EXTRACT[extract_question]
    EXTRACT -->|error| END([END])
    EXTRACT --> SELECT[select_tables]
    SELECT -->|error| END
    SELECT --> GENERATE[generate_sql<br/>SQL Guard + AST access]
    GENERATE -->|error| END
    GENERATE --> CONFIDENCE[confidence_gate]
    CONFIDENCE -->|error or rejected| END
    CONFIDENCE --> EXECUTE[execute_sql]
    EXECUTE -->|success| END
    EXECUTE -->|retryable error and repair budget remains| REPAIR[repair_sql<br/>revalidate repaired SQL]
    EXECUTE -->|abort, security error or budget exhausted| END
    REPAIR -->|error| END
    REPAIR --> GENERATE
```

The planner uses catalog and metric context. SQL must contain one read-only
`SELECT` or CTE, pass application-level table/column/region policy and execute
against a read-only database. Recoverable execution failures receive at most two
repair attempts. Provider failures do not enter the SQL repair loop.

### Ordered analysis execution

```mermaid
flowchart TD
    START([ordered analysis_requests]) --> NEXT{next action}
    NEXT -->|denied by policy| ERROR[structured action error]
    NEXT -->|forecast| FORECAST[MRR forecast]
    NEXT -->|anomaly| ANOMALY[single-region anomaly]
    NEXT -->|anomaly_scan| SCAN[ranked regional anomaly scan]
    NEXT -->|attribution| ATTRIB[MRR change attribution]

    FORECAST --> RESULT[action result]
    ANOMALY --> RESULT
    SCAN --> RESULT
    ATTRIB --> RESULT

    RESULT --> MORE{more actions?}
    ERROR --> MORE
    MORE -->|yes| NEXT
    MORE -->|no| STATUS[success / partial_success / error]
```

Each successful action emits one `analysis` event. A failed action emits an
`error` event while later actions continue. The final event carries aggregate
status and an `analysis_actions` summary.

### Runtime verification

The verifier checks SQL shape, recognized metric formulas, active-date filters,
forecast horizon continuity, anomaly evidence and attribution reconciliation.
It emits a separate `verification` status and never changes the underlying
tool result.

```text
contract_consistent  deterministic contracts passed
needs_review         evidence is incomplete or ambiguous
inconsistent         a critical contract failed
not_applicable       no supported tool result was produced
verified             reserved for an independent truth comparison; not emitted
```

The verifier cannot label a result `verified` without an independent production
reference. This prevents a second LLM or a structural check from being mistaken
for proof of the business value.

## Business data and metrics

The synthetic data window is `2024-10-01` through `2026-09-30`.

| Table | Purpose |
|---|---|
| `accounts` | Customer identity, industry, region and owner |
| `plans` | Starter through Enterprise pricing |
| `subscriptions` | Lifecycle, seats and monthly MRR |
| `invoices` | Illustrative billing records |
| `payments` | Illustrative payment records |
| `product_events` | Synthetic product usage events |
| `churn_events` | Churn date, reason and MRR lost |
| `sales_reps` | Region and team ownership |

Semantic metrics:

- MRR: active subscription MRR at a period end.
- ARR: current MRR × 12.
- Customer churn rate.
- MRR churn rate.
- Net revenue retention.

The catalog supplies table metadata, columns, SQL examples, table-selection
examples and metric formulas. See `catalog/metrics.yaml`.

### Verified analysis examples

```text
Forecast MRR for the next 3 months, detect APAC churn anomalies,
and explain the September MRR drop.
```

This produces three ordered actions:

1. MA6 forecast with 6.94% backtest MAPE and three forecast points.
2. APAC 2026-07 churn anomaly with 7 events and Critical severity.
3. 2026-09 attribution with a -30,020 MRR change and Enterprise as the primary
   plan driver at -29,446 and 98.1% coverage.

The forecast repeats the latest six-month average and is a baseline, not a
financial planning model. Attribution contributions are associations; churn
reasons are supporting evidence and are not additive to the reconciled
dimension deltas.

## API

Authentication is optional in development and required in production mode.
When enabled, pass:

```http
Authorization: Bearer <token>
```

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | API, Checkpoint and memory status |
| `GET` | `/` | Service descriptor and UI/docs links |
| `POST` | `/chat/stream` | Stream one agent turn as NDJSON |
| `GET` | `/threads/{thread_id}/history` | Restore thread history and context metadata |
| `GET` | `/data-sources` | List sources visible to the current user |
| `GET` | `/data-sources/{source_id}/inventory` | Inspect allowlisted source tables |
| `GET` | `/users/{user_id}/memories` | List user preferences and facts |
| `POST` | `/users/{user_id}/memories` | Create a user-scoped memory |
| `DELETE` | `/users/{user_id}/memories/{key}` | Delete a user-scoped memory |
| `GET` | `/observability/traces/{thread_id}` | Read payload-reduced request traces |
| `GET` | `/metrics/runtime` | Inspect cache, auth, storage and pgvector configuration |

`POST /chat/stream` returns `application/x-ndjson`. Event types are `route`,
`step`, `sql`, `rows`, `analysis`, `verification`, `error` and `final`.
Each line contains
`event_id`, `thread_id`, `turn_id`, `sequence`, `type`, `stage`, `timestamp`
and `data`. Every stream ends with a `final` event, including failures.

## Safety and access control

SQL and analysis access are enforced in code:

- one read-only `SELECT` or `WITH ... SELECT` statement;
- DDL, DML, `PRAGMA`, `ATTACH`, `DETACH`, `VACUUM` and multiple statements are
  rejected;
- `sqlglot` enforces table, column and region policy;
- unrestricted `OR` branches and negative region predicates are rejected;
- access validation runs again after SQL repair;
- analytics SQLite connections use read-only mode and `query_only`;
- analysis requests require allowed tables, regions and `source_id`;
- thread, memory, trace and request identity boundaries are checked;
- audit records mask literals and common credential/PII patterns;
- Gold SQL is never a production fallback.
- Runtime verification never rewrites tool evidence or promotes unchecked
  output to `verified`.

The current row policy assumes `accounts.region`. PostgreSQL row-level security
is documented as a future production layer, not implemented in the SQLite MVP.

## Optional and non-deployed boundaries

### MCP

MCP discovery is default-off. The adapter supports stdio, SSE and streamable
HTTP, `mcp_` prefixes, allowlists, bounded timeouts/tool counts and structured
failures. No production MCP server is enabled, and external tools are not yet
bound to a free-form main-agent loop.

### pgvector

`agent/pgvector_memory.py` provides an optional user-scoped adapter. Every query
includes `WHERE user_id = %s`, parameterized values and embedding validation.
Contract tests inject a fake DB-API connection. No live PostgreSQL/pgvector
service or embedding provider is claimed.

### Data sources

`saas_sqlite` supports SQL analysis. `saas_csv_inventory` supports source
inventory and sampling metadata, not the current MRR SQL workflows.

## Evaluation and observability

The Gold evaluation suite uses semantic result match as the primary metric.
Strict column matching remains a diagnostic because aliases and result-shape
variation should not hide an otherwise correct answer.

Run the deterministic checks:

```powershell
python catalog\validate_catalog.py
python evals\validate_gold_questions.py
python evals\validate_sql_guard.py
python evals\validate_analysis_cases.py
python evals\validate_agent_routing.py
python evals\validate_streaming_cases.py
python -m unittest tests.test_verification -v
python -m unittest discover -s tests -q
python -m pip check
```

Run the Gold ledger:

```powershell
python -m evals.run_evaluation --mode fixture `
  --baseline evals\baselines\fixture_30.json
```

Run the controlled failure cases:

```powershell
python -m evals.run_failure_cases
```

Fixture evaluation validates graph and SQL execution regression. The project
also has a previously verified real DeepSeek semantic run at 30/30, but fixture
latency and token values do not represent real-model quality or cost.

Observability includes:

- per-case JSONL ledgers and summary JSON;
- semantic, strict, latency, retry and token/cost diagnostics;
- request-correlated stream events, history and SQL audit;
- contract-consistency checks for SQL and each analysis action;
- per-thread traces with full result rows omitted;
- Human Review packet preparation and decision logging;
- runtime metrics for cache, rate limit, storage and pgvector configuration.

See [Evaluation and observability](docs/B6_REPORT.md).

## Configuration

Environment variables are documented in `.env.example`. Common settings:

```text
DEEPSEEK_API_KEY
DEEPSEEK_BASE_URL
DEEPSEEK_MODEL
SAAS_AUTH_ENABLED
SAAS_AUTH_TOKENS
SAAS_POLICY_FILE
SAAS_CHECKPOINT_DB
SAAS_MEMORY_DB
SAAS_ANALYSIS_CACHE_SIZE
SAAS_ANALYSIS_CACHE_TTL_SECONDS
SAAS_RATE_LIMIT_CAPACITY
SAAS_RATE_LIMIT_REFILL_PER_SECOND
SAAS_DATA_SOURCES_FILE
SAAS_MCP_CONFIG_FILE
SAAS_PGVECTOR_DSN
```

For local bearer authentication:

```powershell
$env:SAAS_AUTH_ENABLED = "true"
$env:SAAS_AUTH_TOKENS = '{"replace-with-a-token":"apac_analyst"}'
$env:SAAS_POLICY_FILE = "catalog\access_policy.yaml"
powershell -ExecutionPolicy Bypass -File scripts\run_dev.ps1
```

Production configuration validation:

```powershell
$env:SAAS_ENV = "production"
python scripts\validate_production_config.py
```

## Useful commands

Main agent:

```powershell
python -m agent.main_agent "Forecast MRR for the next 3 months"
python -m agent.main_agent "What is the MRR as of 2026-09-30?" --fixture
```

Focused analysis:

```powershell
python -m agent.analysis.forecast --horizon 3
python -m agent.analysis.anomaly --scan-regions --report
python -m agent.analysis.attribution --report
```

Text2SQL:

```powershell
python -m agent.minimal_text2sql --eval
python -m agent.llm_text2sql "What is the MRR as of 2026-09-30?"
python -m agent.llm_text2sql --review "Show monthly MRR by plan"
```

API and UI separately:

```powershell
uvicorn api.app:app --reload
streamlit run ui/app.py
```

The `--fixture` mode is for offline evaluation only. It is not a production
fallback.

## Known limitations

- Intent routing is explicit and rule-based for the current action catalog.
- The confidence gate is rule-based, not an LLM judge.
- Runtime verification proves available contracts, not independent business
  truth; `verified` remains reserved.
- Context summaries and token estimates are deterministic approximations.
- Analysis cache and rate limiting are process-local.
- Trace and audit storage use local JSONL files.
- Regional anomaly scans are sequential and currently cover churn counts.
- The verified database is SQLite; PostgreSQL/pgvector remains optional.
- Docker Compose is validated, but image execution is still unverified here.
- No production MCP server is enabled.
- The B10 publication bundle remains excluded under `drafts/b10/`.

## Repository map

```text
agent/          Main agent, Text2SQL, analysis, auth, cache, memory and tracing
api/            FastAPI application and endpoints
ui/             Streamlit client and domain charts
catalog/        Semantic metadata, source registry and access policy
data/           Deterministic generator and local runtime data
evals/          Gold, analysis, routing, streaming, safety and failure suites
tests/          Unit and integration tests
scripts/        Local launcher, GIF generator and production validation
docs/           Architecture, stage reports and public portfolio material
drafts/b10/     Unpublished B10 publication candidates
assets/         Architecture and demo assets
```

Recommended reading order:

1. [Architecture](docs/ARCHITECTURE.md)
2. [SQL reliability and safety](docs/B3_REPORT.md)
3. [MRR forecast](docs/B4_2_REPORT.md) and [attribution](docs/B4_3_REPORT.md)
4. [Streaming, API, UI, context and memory](docs/B5_REPORT.md)
5. [Evaluation and observability](docs/B6_REPORT.md)
6. [Production hardening](docs/B8_3_REPORT.md)
7. [Advanced workflows and optional boundaries](docs/B9_REPORT.md)
8. [B10 completion report](docs/B10_REPORT.md)
9. [Runtime result verification](docs/RUNTIME_VERIFICATION.md)
10. [Demo script](docs/DEMO_SCRIPT.md) and
   [interview walkthrough](docs/INTERVIEW_WALKTHROUGH.md)
11. [Project resume](docs/RESUME_PROJECT_EXPERIENCE.md)

## Project status

B1-B10 plus runtime result verification are complete. The verified runtime
remains the local SQLite application.
MCP and pgvector are implemented, default-off adapter boundaries and must not be
described as deployed. The project is publicly released under Apache-2.0.

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening
a pull request, and follow the [Code of Conduct](CODE_OF_CONDUCT.md).

Report permission bypasses, credential exposure or cross-user access issues
through the private channel described in [SECURITY.md](SECURITY.md).

## License

Licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for
copyright and attribution information.

Citation metadata is available in [CITATION.cff](CITATION.cff).
