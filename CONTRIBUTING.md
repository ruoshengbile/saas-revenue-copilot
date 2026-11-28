# Contributing

## Project status

SaaS Revenue Copilot is publicly available under the Apache License 2.0.
Constructive issues and pull requests are welcome through GitHub.

## Local development

1. Create and activate a Python 3.13 virtual environment.
2. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Generate the deterministic local dataset if it is absent:

   ```powershell
   python data\generate_saas_data.py
   ```

   Do not regenerate the dataset unless the schema or generator intentionally
   changes. Existing data is a stable evaluation baseline.

4. Run the deterministic verification suite:

   ```powershell
   python catalog\validate_catalog.py
   python evals\validate_gold_questions.py
   python evals\validate_sql_guard.py
   python evals\validate_analysis_cases.py
   python evals\validate_agent_routing.py
   python evals\validate_streaming_cases.py
python -m unittest tests.test_verification -v
   python -m evals.run_evaluation --mode fixture `
     --baseline evals\baselines\fixture_30.json
   python -m unittest discover -s tests -q
   python -m pip check
   ```

## Change rules

- Keep semantic result matching as the primary SQL evaluation metric.
- Never use Gold SQL as a runtime fallback.
- Preserve one read-only SQL statement and rerun access validation after repair.
- Keep analysis failure state and authorization per action.
- Resolve data sources by registered `source_id`; do not accept prompt-provided
  paths or DSNs.
- Do not claim live MCP or PostgreSQL/pgvector deployment without operational
  evidence.
- Add a regression test for every bug fix or state-contract change.
- Preserve the `verification` event and do not promote a result to `verified`
  without an independent truth comparison.
- Do not commit `.env`, provider keys, local SQLite state, runtime audit data or
  unpublished drafts under `drafts/` or private operations files under
  `.internal/`.

By submitting a contribution, you agree that it may be distributed under the
project's Apache License 2.0.

## Pull-request evidence

A contribution should state:

- problem and affected boundary;
- chosen behavior and failure semantics;
- commands executed with results;
- whether any numerical or architecture claim changed.

For SQL, streaming or analysis changes, include the relevant focused test output
in addition to the full suite.

## Security

Do not report credentials, permission bypasses or cross-user access issues in a
public issue. Follow `SECURITY.md`.
