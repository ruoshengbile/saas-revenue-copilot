# SaaS Revenue & Retention Copilot v0.1.0

Initial public release under the Apache License 2.0.

## Highlights

- Safe, catalog-grounded Text2SQL with bounded repair and AST access control.
- Forecast, churn anomaly, regional anomaly scan and MRR attribution workflows.
- Ordered multi-analysis with partial success and failed-action continuation.
- FastAPI NDJSON streaming and a Streamlit evidence UI.
- Persistent threads, bounded context and user-scoped memory.
- Deterministic runtime verification for tool evidence.
- Gold evaluation, tracing, SQL audit and Human Review.
- Default-off data-source, MCP and pgvector boundaries.

## Verification

```text
135/135 unit and integration tests
30/30 Gold Questions with semantic result match
5/5 analysis cases
6/6 routing cases
6/6 streaming cases
12/12 SQL Guard cases
3/3 controlled failures
```

## Start

```powershell
python -m pip install -r requirements.txt
python data\generate_saas_data.py
powershell -ExecutionPolicy Bypass -File scripts\run_dev.ps1
```

## Important boundaries

- The dataset is synthetic.
- MCP and PostgreSQL/pgvector are not deployed in the verified environment.
- Runtime verification proves available contracts, not independent business
  truth; `verified` remains reserved.

See `README.md`, `docs/RUNTIME_VERIFICATION.md` and `SECURITY.md` for details.
