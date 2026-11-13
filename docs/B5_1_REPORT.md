# B5.1: Streaming Event Contract

## Goal

Convert main-agent Graph updates into ordered, serializable events that a
FastAPI endpoint and UI can consume without knowing LangGraph internals.

## OpenChatBI reference boundary

- `StreamToken` and `StreamStep` separate model tokens from node/tool progress:
  `openchatbi/streaming.py`.
- The API converts event objects to NDJSON records:
  `sample_api/async_api.py`.
- The web response terminates with an explicit interrupt or final answer.

The SaaS MVP uses node-level events only in B5.1. Model-token streaming can be
added without changing the event envelope.

## Event contract

Every event contains:

```text
event_id
thread_id
turn_id
sequence
type
stage
timestamp
data
```

Supported event types:

```text
route
step
sql
rows
analysis
error
final
```

Event order:

```text
analysis: route -> step -> analysis -> final
text2sql: route -> step -> sql -> rows -> final
failure:  route -> step -> error -> final
```

`sequence` starts at zero for each turn and increases without gaps. `event_id`
combines thread, turn and sequence so event IDs remain unique across multiple
turns in the same thread. The stream always ends with `final`, including
failure paths.

## Interface

```python
stream_graph_events(graph, question=..., thread_id=...)
stream_graph_ndjson(graph, question=..., thread_id=...)
```

The Graph is consumed with `stream_mode="updates"`. The adapter maintains a
combined state so the final event can include route, status, answer and error.

## Failure handling

- Node errors become `error` events.
- A result payload is not emitted as `analysis` when the node status is error.
- Unexpected streaming exceptions still produce `error` and `final` events.
- Every NDJSON line is independently parseable JSON.

## Verification

```text
streaming unit tests: 4/4
streaming cases: 4/4
```

## Commands

```powershell
python -m unittest tests.test_streaming -v
python evals\validate_streaming_cases.py
```

## Limitations

- B5.1 is not yet an HTTP endpoint.
- Events are node-level, not token-level.
- Stream replay and checkpoint resume are B5.2 scope.
- The event envelope is versioned by code, not yet by an explicit schema version.
