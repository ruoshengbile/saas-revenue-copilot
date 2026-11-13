# B9: Advanced Capabilities

## Delivered

- B9.1 ordered multi-analysis and multi-turn continuation.
- B9.2 allowlisted MCP discovery and registry-backed data sources.
- B9.3 multi-region churn anomaly scan, richer MRR attribution evidence and an
  optional pgvector retrieval adapter.

## Architecture

```text
Main Agent
  -> ordered deterministic analysis actions
       -> registered SQLite source
       -> forecast / anomaly / regional scan / attribution
  -> Text2SQL

Optional boundaries
  -> MCP tool discovery with allowlists
  -> CSV source inventory
  -> pgvector user-scoped memory retrieval
```

## Safety decisions

- Action authorization remains per action.
- Data sources are resolved by registry id, not user-provided paths.
- MCP tools are allowlisted and bounded.
- Regional scans honor row-level region policy.
- pgvector retrieval always includes the owning `user_id`.
- Supporting churn reasons never enter the reconciled MRR delta.
- Gold SQL is never used as a production fallback.

## Verification

- unit and integration tests: 127/127
- Gold questions: 30/30
- analysis cases: 5/5
- routing cases: 6/6
- streaming cases: 6/6
- SQL guard cases: 12/12
- source function docstrings: 307/307
- Multi-analysis ordering, partial success and continuation.
- Routing and streaming cases include the regional scan.
- Regional scan detects APAC 2026-07 as the primary Critical incident.
- Attribution still reconciles Enterprise to -29,446 within the -30,020 drop.
- Source, MCP and pgvector adapter contract tests pass.
- Full unit, Gold, SQL guard, catalog and dependency checks are run at stage
  closure.

## Explicit non-claims

- No production MCP server is enabled.
- No live PostgreSQL/pgvector service was deployed or tested.
- External MCP tools are not yet part of a free-form LLM tool-calling loop.
- CSV sources support inventory, not the current SQL analytics workflows.
