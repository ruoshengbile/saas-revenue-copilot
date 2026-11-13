# B2.1 Minimal Text2SQL Agent

This is the first executable agent graph in the project.

```text
START
→ extract_question
→ select_tables
→ generate_sql
→ execute_sql
→ END
```

The current LLM is a fixture reader over `evals/gold_questions.yaml`. It is
deliberately deterministic so we can validate the graph and SQL execution
before spending tokens on a real model.

Run one known question:

```powershell
python -m agent.minimal_text2sql "What is the MRR as of 2026-09-30?"
```

Run all Gold Questions:

```powershell
python -m agent.minimal_text2sql --eval
```

Run the first 5 questions:

```powershell
python -m agent.minimal_text2sql --eval --limit 5
```

Next step: replace `FakeLLM` with a real chat model that returns a structured
query plan, then compare execution accuracy against the same Gold Questions.

## B2.2 DeepSeek-backed planner

Set the provider configuration:

```powershell
$env:DEEPSEEK_API_KEY="..."
$env:DEEPSEEK_BASE_URL="https://api.deepseek.com"
$env:DEEPSEEK_MODEL="deepseek-flash"
```

If your provider exposes a different model id, change only `DEEPSEEK_MODEL`.

Run one question:

```powershell
python -m agent.llm_text2sql "What is the MRR as of 2026-09-30?"
```

Run result-match evaluation:

```powershell
python -m agent.llm_text2sql --eval --limit 5
```

The evaluator reports three levels:

- `execution`: SQL ran without error.
- `strict`: same columns, order and values as Gold SQL.
- `semantic`: Gold columns can be found in the generated result, extra columns
  are ignored, row order is ignored, month values are compared at month grain,
  and numeric values use a small tolerance.

## B3 SQL repair loop

The graph now supports one or two execution-error repairs:

```text
execute_sql
→ success: END
→ error and retry budget remains: repair_sql
→ repair_sql -> generate_sql -> execute_sql
→ retry budget exhausted: END
```

`repair_sql` receives the original question, the failed SQL, and the database
error, then asks the planner for a corrected query. The maximum number of
repairs is controlled by `MAX_SQL_RETRIES` in `minimal_text2sql.py`.

## Provider failures

LLM provider failures are separate from SQL execution failures:

- timeout / connection / 429 / 5xx: retry with short exponential backoff
- 401 / 403 / invalid key: fail immediately
- after retries: return a clear `LLM provider unavailable` error
- repair-provider failure: stop the graph and preserve the original SQL error

The graph does not execute SQL when planning fails, and does not loop forever
when the repair provider is unavailable.

## Confidence and audit

The optional confidence gate uses deterministic checks before execution:

- grouping question without GROUP BY
- time-series wording without time grouping
- time-window wording without a date filter
- `SELECT *`
- no selected tables

Enable it in the CLI with `--review`. The gate asks for approve/edit/reject and
does not execute rejected SQL. Every execution is appended to
`data/audit/sql_audit.jsonl`.

Dangerous SQL cases:

```powershell
python evals\validate_sql_guard.py
```

Run the repair regression tests:

```powershell
python -m unittest discover -s tests -v
```
