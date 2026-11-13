# B5: Streaming, API, UI, Context and Memory

## B5 completion

```text
B5.1 NDJSON event contract                 complete
B5.2 FastAPI and SQLite checkpoint resume  complete
B5.3 Streamlit evidence UI                 complete
B5.4 bounded context and follow-ups        complete
B5.5 explicit cross-thread user memory     complete
```

## Runtime architecture

```text
Streamlit UI
  -> FastAPI /chat/stream (NDJSON)
  -> main Agent
       -> Text2SQL graph
       -> data_analysis tool
  -> SQLite Checkpointer
  -> SQLite Store for user memory
```

The UI never accesses Agent internals or storage directly.

## User-visible capabilities

- Real-time route and step events.
- SQL and result table display.
- Forecast, anomaly and attribution charts.
- Thread history and continuation.
- Cross-thread user preferences and facts.
- Bounded context for long conversations.

## Verification

```text
unit and integration tests: 74/74
direct analysis cases:       4/4
agent routing cases:         4/4
streaming cases:             4/4
Gold SQL validation:        30/30
dangerous SQL cases:        12/12
catalog validation:          pass
pip check:                   pass
```

## Detailed reports

- `B5_1_REPORT.md`
- `B5_2_REPORT.md`
- `B5_3_REPORT.md`
- `B5_4_REPORT.md`
- `B5_5_REPORT.md`
