# PostgreSQL and pgvector Migration

This is an optional production path. SQLite remains the verified local backend.

## Why PostgreSQL

- Server-enforced read-only roles.
- Row-level security policies.
- Concurrent multi-user access.
- Centralized backup and retention.
- Audit storage independent of application hosts.

## Required setup

```sql
CREATE ROLE saas_analytics_ro LOGIN PASSWORD '<secret>';
GRANT CONNECT ON DATABASE saas TO saas_analytics_ro;
GRANT USAGE ON SCHEMA public TO saas_analytics_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO saas_analytics_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT ON TABLES TO saas_analytics_ro;
```

Apply [pgvector_schema.sql](postgres/pgvector_schema.sql) as an administrator.

## Migration principles

1. Keep the application AST policy as a first line of defense.
2. Add PostgreSQL row-level security as a second independent boundary.
3. Use a SELECT-only role for analytics connections.
4. Use a separate writable role only for Checkpoint and memory stores.
5. Never place the writable database credential in the Streamlit container.
6. Use pgvector only for user-scoped memory retrieval, not for factual metric
   computation.

## Query compatibility work

The current SQL generator targets SQLite date functions such as `date(...)` and
`strftime(...)`. Before switching analytics to PostgreSQL:

- compile date expressions for the PostgreSQL dialect;
- run the 30 Gold questions against PostgreSQL;
- compare semantic results with the SQLite baseline;
- validate the new read-only role and row-level policies;
- re-run the SQL injection and cross-tenant tests.

## pgvector retrieval

The schema stores a 1536-dimensional embedding with an HNSW cosine index.
Retrieval must always include the user namespace and only memory rows owned by
that user.

```sql
SELECT content, 1 - (embedding <=> :query_embedding) AS similarity
FROM user_memories
WHERE user_id = :user_id
ORDER BY embedding <=> :query_embedding
LIMIT 5;
```

## Current status

```text
SQLite read-only execution: implemented and tested
PostgreSQL schema proposal: documented
pgvector Python adapter: implemented
pgvector adapter contract tests: pass with injected DB-API connections
live PostgreSQL/pgvector retrieval: not deployed or tested
```

`agent/pgvector_memory.py` is disabled unless `SAAS_PGVECTOR_DSN` is configured.
It always scopes retrieval by `user_id` and never participates in factual metric
calculation. This remains a migration plan plus an optional adapter, not a claim
that PostgreSQL has been deployed.
