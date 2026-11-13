# B8.3: Production Readiness and PostgreSQL Plan

## Implemented

- Per-user token-bucket rate limiting.
- Runtime metrics endpoint with cache and storage status.
- Production configuration validation.
- PostgreSQL/pgvector schema and migration plan.
- Explicit read-only database role guidance.
- Documentation separating verified SQLite behavior from optional PostgreSQL
  migration work.

## Runtime checks

```text
GET /metrics/runtime
python scripts/validate_production_config.py
```

Production mode requires:

- authentication enabled;
- non-empty tokens of at least 16 characters;
- an access-policy file;
- a valid checkpoint directory;
- a configured DeepSeek key.

## PostgreSQL decision

PostgreSQL is not installed or claimed as tested in this environment. The
documented production path uses:

- a SELECT-only analytics role;
- PostgreSQL row-level security beyond the application AST policy;
- pgvector with HNSW for user-scoped long-term memory;
- separate writable credentials only for Checkpoint and memory persistence.

The query layer must be dialect-compiled and re-evaluated before migration.

## Verification

```text
rate-limit tests: pass
runtime metrics test: pass
production config validation: pass
SQLite read-only enforcement: pass
```

## Limitations

- Rate limiting is in-process; multi-worker deployment needs Redis or another
  shared limiter.
- PostgreSQL and pgvector are migration plans, not running services.
- Embedding generation and vector retrieval are not enabled in the current
  SQLite implementation.
