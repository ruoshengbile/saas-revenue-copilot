# B4.4: Data Analysis Tool and Main-Agent Routing

## Goal

Expose forecast, churn anomaly detection and MRR attribution through one
stable `data_analysis` tool, then route user questions between that tool and
the existing Text2SQL graph.

## OpenChatBI reference boundary

OpenChatBI binds Text2SQL and `data_analysis` to an LLM, executes selected tools
through `ToolNode`, and returns tool results to the LLM for another turn.

The SaaS project uses a smaller main graph:

```text
route_request
  ├─ text2sql
  ├─ data_analysis
  └─ unsupported
```

The router is deterministic in this MVP. Text2SQL generation still uses the
configured planner; Gold SQL is used only in explicit offline evaluation.

This choice keeps routing reproducible and makes failure attribution clear.
The `IntentRouter` interface allows a future LLM router without changing the
analysis tool or execution nodes.

## Tool contract

`data_analysis` accepts:

```text
action: forecast | anomaly | attribution
reasoning: why the analysis is needed
```

Action-specific fields:

- Forecast: `horizon`, `method`
- Anomaly: `region`, `frequency`, date windows, baseline and threshold
- Attribution: baseline/current dates, dimensions, direction and coverage

The tool returns the underlying structured result plus:

```text
tool = data_analysis
action = selected action
request = validated request for traceability
```

Invalid parameters and runtime exceptions return `status=error`; they do not
escape the graph as unhandled exceptions.

## Main-agent state

```text
question
route
route_reason
analysis_request
analysis_result
text2sql_result
answer
status
error
```

The graph uses one conditional edge after `route_request`. Analysis routes do
not initialize a model provider because the analysis modules are local and
deterministic. A Text2SQL graph is initialized lazily only when that route is
selected.

## Routed examples

```text
Forecast MRR for the next 3 months
  -> data_analysis / forecast
  -> MA6, 3 forecast points, MAPE 6.94%

Detect APAC churn anomalies between 2025-10-01 and 2026-09-30
  -> data_analysis / anomaly
  -> 2026-07 flagged as Critical

Why did MRR drop between 2026-08-31 and 2026-09-30?
  -> data_analysis / attribution
  -> plan is the primary dimension; Enterprise is the root cause

What is the MRR as of 2026-09-30?
  -> text2sql
  -> SQL execution returns 181,335
```

## Failure paths

- Empty question: `unsupported`.
- Invalid analysis parameters: structured tool error.
- Analysis runtime exception: graph returns `status=error`.
- Missing Text2SQL graph: explicit configuration error.
- Provider setup failure: lazy Text2SQL initialization returns an error.
- Missing API key affects only routes that need the real Text2SQL planner.
- `--fixture` is an explicit offline evaluation mode, not a production fallback.

## Commands

```powershell
python -m agent.main_agent "Forecast MRR for the next 3 months"
python -m agent.main_agent "What is the MRR as of 2026-09-30?" --fixture
python evals\validate_agent_routing.py
python -m unittest tests.test_data_analysis tests.test_main_agent -v
```

## Verification

```text
unit tests: 39/39
direct analysis cases: 4/4
agent routing cases: 4/4
Gold SQL validation: 30/30
dangerous SQL cases: 12/12
```

## Limitations

- The production router uses explicit intent patterns rather than an LLM
  classifier.
- The single-action contract in this report was extended by B9.1, which chains
  ordered analysis actions while retaining compatibility fields.
- The analysis tool currently targets the SaaS SQLite database and MRR/churn
  workflows.
- Conversation persistence and streaming remain B5 scope.
