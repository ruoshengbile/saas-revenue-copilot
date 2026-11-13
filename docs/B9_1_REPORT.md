# B9.1: Multi-Analysis and Multi-Turn Continuation

## Goal

Allow one user turn to request several deterministic analyses, execute them in
the order requested, preserve each action's evidence and failure, and return
one combined answer.

Example:

```text
Forecast MRR for the next 3 months, detect APAC churn anomalies,
and explain the September MRR drop.
```

## OpenChatBI comparison

OpenChatBI delegates analysis to a tool-calling sub-agent. Its prompt defines
workflow playbooks for forecasting, anomaly detection, drill-down, correlation
and business combination analysis. The sub-agent can choose and sequence tools
through an LLM, with an isolated child checkpoint namespace.

The SaaS project keeps the same useful product behavior but makes the current
three actions deterministic:

```text
ordered action list
  -> authorize each action
  -> execute each action
  -> preserve success/error per action
  -> map them to the structured report
  -> combine the final response
```

This is more reproducible and easier to audit than free-form tool selection,
but it does not yet support arbitrary combinations such as Python correlation
or external tools. That broader orchestration belongs to later B9 work.

## State contract

New additive fields:

```text
analysis_requests: ordered request list
analysis_results: ordered result list
```

Compatibility fields remain:

```text
analysis_request: first request
analysis_result: first result
```

The completed turn history records `analysis_actions`, containing each action,
status, error and normalized request. This lets a later turn inspect which
analysis succeeded or failed without replaying the full result.

## Status semantics

```text
success          every requested action completed
partial_success  at least one completed and at least one failed
error            every requested action failed
```

An action marked `no_anomaly` is still an executed analysis and therefore does
not fail the turn.

## Safety and failure paths

- Each action is checked separately against allowed tables and regions.
- An unauthorized action is not invoked.
- A tool exception affects only that action.
- Repeated action names in one prompt are deduplicated.
- Cached analysis remains scoped by the normal deterministic cache key.
- A partial failure cannot hide successful evidence.
- Gold SQL is not involved in fallback behavior.

## Streaming contract

A successful three-action request produces:

```text
route
step -> analysis(forecast)
step -> analysis(anomaly)
step -> analysis(attribution)
final
```

A failed item produces `step -> error` for that item while later actions still
execute. The final event carries aggregate status and an `analysis_actions`
summary.

## Multi-turn continuation

The compacted context now exposes each prior action and status. If the latest
analysis turn contains a failed action, `Continue the missing analysis.`
recovers that action and its normalized request parameters. An explicit new
follow-up such as `Now explain the September MRR drop.` still selects only the
requested action. Full prior turn history remains in the checkpoint, while the
router receives bounded deterministic context.

## Verification

```text
focused main-agent and streaming tests: 21/21
routing cases: 6/6
streaming cases: 6/6
combined analysis result:
  forecast -> MA6, MAPE 6.94%
  anomaly  -> APAC 2026-07, Critical
  attribution -> Enterprise, 98.1% plan coverage
```

Full verification:

```text
unit and integration tests: 127/127
Gold questions: 30/30
analysis cases: 5/5
routing cases: 6/6
streaming cases: 6/6
SQL guard cases: 12/12
catalog validation: pass
pip check: pass
source function docstrings: 307/307
```

## Limitations

- Intent routing is still explicit and rule-based.
- Action request parameters are parsed from the combined question; complex
  prompts with different date windows per action may need a planner.
- B9.3 extends the UI to render every chartable analysis in a multi-action turn.
- No MCP, multi-source adapter or arbitrary model-authored analysis plan is
  included in B9.1.
