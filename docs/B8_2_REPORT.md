# B8.2: Cache, Model Routing and Circuit Breaker

Status: accepted complete.

## Goal

Reduce repeated deterministic work, make analytics database access physically
read-only, and prevent a failing primary model provider from repeatedly stalling
every Text2SQL request.

## Analysis cache

`agent/cache.py` implements a thread-safe TTL/LRU cache.

`data_analysis` caches successful forecast, anomaly and attribution results with
keys containing:

- action and normalized parameters;
- database path;
- database file size and modification time.

Reasoning text is excluded from the key. Error results are never cached. Returned
values are deep-copied so a caller cannot mutate another request's cached result.

Configuration:

```text
SAAS_ANALYSIS_CACHE_SIZE=128
SAAS_ANALYSIS_CACHE_TTL_SECONDS=300
```

Responses expose `cache_hit` and `cache_backend`.

## Read-only database connections

`agent/db.py` opens SQLite with:

```text
file:<database>?mode=ro
PRAGMA query_only = ON
```

All analytics loaders and Text2SQL execution use this connection. The writable
Checkpoint and memory stores use separate connections because they must persist
state.

## Model routing and circuit breaker

The production Text2SQL factory now wraps the primary planner in
`ResilientPlanner`.

States:

```text
closed    -> primary provider
open      -> skip primary and use configured fallback
half_open -> allow one probe after the cooldown
```

Configuration:

```text
SAAS_CIRCUIT_FAILURE_THRESHOLD=3
SAAS_CIRCUIT_RECOVERY_SECONDS=30
FALLBACK_DEEPSEEK_API_KEY=<optional>
FALLBACK_DEEPSEEK_BASE_URL=https://api.deepseek.com
FALLBACK_DEEPSEEK_MODEL=<optional>
```

The fallback is another configured model provider, never a Gold SQL fixture. If
no fallback is configured, the request fails with a circuit-open error instead of
inventing an answer.

The selected `primary` or `fallback` route is stored in Text2SQL state and
included in the SQL stream event for observability.

## Verification

```text
TTL/LRU cache tests: pass
analysis cache hit/miss test: pass
read-only database write rejection: pass
circuit open/recovery tests: pass
fallback planner test: pass
```

## Limitations

- Cache is process-local, not Redis.
- Cache invalidation uses database file fingerprint and TTL.
- Provider routing is failover-only; it does not dynamically choose the cheapest
  model by question complexity.
- The fallback provider requires separate credentials and is not simulated in
  production.
