# Demo Script

![Portfolio demo](../assets/demo-overview.gif)

## Before recording

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_dev.ps1
```

Open `http://127.0.0.1:8501`.

## Demo flow

### 1. Ordinary SQL question

Prompt:

```text
What is the MRR as of 2026-09-30?
```

Show:

- route is `text2sql`;
- generated SQL;
- result table with `181,335.00`;
- Agent evidence and traceability.

### 2. Forecast

Prompt:

```text
Forecast MRR for the next 3 months.
```

Show:

- route to `data_analysis`;
- selected baseline MA6;
- forecast periods 2026-10 through 2026-12;
- forecast value `213,019.83`;
- backtest MAPE `6.94%`;
- line chart.

### 3. Anomaly

Prompt:

```text
Detect APAC churn anomalies between 2025-10-01 and 2026-09-30.
```

Show:

- 2026-07 is flagged;
- actual churn `7` versus robust expected `0`;
- severity `Critical`;
- actual/expected chart.

### 4. Attribution

Prompt:

```text
Why did MRR drop between 2026-08-31 and 2026-09-30?
```

Show:

- net MRR delta `-30,020`;
- Enterprise contributes `-29,446`;
- region root causes Europe and North America;
- plan/region/sales-rep reconciliation;
- attribution bar chart.

### 5. Memory and resume

- Save `Default to APAC.` under a user ID.
- Reload history and show the thread is restored.
- Explain that memory is user-scoped and separate from Checkpoint history.

### 6. Quality evidence

```powershell
python -m evals.run_evaluation --mode fixture
python -m evals.run_failure_cases
python -m unittest discover -s tests -q
```

Show:

- 30/30 fixture Gold;
- three controlled failure categories;
- 135/135 tests;
- verification event and deterministic contract checks;
- dangerous SQL guard.

## Recording checklist

- Do not display `.env` or provider keys.
- Use a new thread ID.
- Keep one successful analysis chart on screen for several seconds.
- Mention semantic result match rather than exact column matching.
- Mention that fixture results do not represent real-model cost or quality.
