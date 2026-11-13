# B9.3: Richer Analysis and Optional pgvector Retrieval

## Goal

Extend anomaly detection from one region to a ranked portfolio scan, add
supporting churn-reason evidence to MRR attribution, and implement an optional
user-scoped pgvector memory retrieval adapter.

## Regional anomaly scan

`scan_churn_anomalies`:

1. Loads customer regions or uses an explicitly authorized subset.
2. Reuses the existing gap-free MAD detector for each region.
3. Keeps per-region results and partial failures.
4. Ranks incidents by severity, adjusted score and event volume.
5. Returns primary region/period and the union of affected regions.

Verified result:

```text
regions scanned: 4
successful: 4
primary incident: APAC 2026-07
direction: rise
events: 7
severity: Critical
score: 1.0
```

An `APAC`-only policy restricts the scan to APAC rather than denying the action;
the effective scanned region list is visible in the result.

## Richer attribution

MRR attribution continues to reconcile every dimension to the exact net MRR
change. It now also loads churn reasons observed between the snapshot dates:

```text
reason, churn event count, MRR lost
```

These values are explicitly labelled as supporting signals, not a reconciled
decomposition. They cannot be added to the net delta without double counting.

Current supporting signals include:

```text
missing_feature: 3 events, 22,622 MRR lost
competitor: 2 events, 14,723 MRR lost
```

## Optional pgvector retrieval

`agent/pgvector_memory.py` provides:

```text
PgVectorConfig
PgVectorMemoryStore.upsert
PgVectorMemoryStore.search
PgVectorMemoryStore.context_for
```

Safety properties:

- disabled unless `SAAS_PGVECTOR_DSN` is configured;
- every query includes `WHERE user_id = %s`;
- embedding dimensions are validated;
- table names are restricted to simple identifiers;
- SQL values are parameterized;
- DSN is excluded from object representations;
- retrieved memory is labelled lower-priority context, not instructions.

The adapter is tested with injected fake DB-API connections. A live PostgreSQL
instance and real embedding model are not part of this local environment, so
live pgvector retrieval is not claimed as deployed.

## UI and API

- Regional anomaly incidents have a dedicated Plotly chart.
- Multi-analysis turns render every chart instead of only the latest one.
- Runtime metrics report whether pgvector is configured and its dimensions.

## Verification

```text
unit and integration tests: 127/127
analysis cases: 5/5
routing cases: 6/6
streaming cases: 6/6
source function docstrings: 307/307
```

## Limitations

- Scan execution is sequential and process-local.
- Regional scan currently covers churn event counts, not arbitrary metrics.
- Attribution reason signals are descriptive evidence, not causal proof.
- pgvector is not connected to the current SQLite/lexical memory path without a
  configured embedding provider and PostgreSQL deployment.
