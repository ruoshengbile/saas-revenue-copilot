# B10.6: Apache-2.0 Open-Source Release

## Decision

As of 2026-11-28, SaaS Revenue Copilot is publicly released under the
**Apache License, Version 2.0**.

The public repository is:

```text
https://github.com/ruoshengbile/saas-revenue-copilot
```

Apache-2.0 was selected to allow commercial and non-commercial use, modification
and distribution while including an explicit patent grant and standard notice
requirements.

## Public-release contents

- Source code, tests, catalog, deterministic data generator and evaluation
  suites.
- Public architecture, component reports, runtime verification documentation,
  demo script and project portfolio material.
- `LICENSE`, `NOTICE`, `CITATION.cff`, `CHANGELOG.md` and release notes.
- Contribution guide, Code of Conduct and Security Policy.
- GitHub issue forms, pull-request template, Dependabot configuration and CI.

## Private operations material

The following local-only development documents are excluded from the public
repository and retained under ignored `.internal/` storage:

- `HANDOFF.md`
- `TUTOR_PROMPT.md`
- `NEW_THREAD_PROMPT.md`

Unpublished editorial and portfolio candidates under `drafts/` are also
excluded by default.

## Data and secrets

- `.env` and provider credentials are excluded.
- Dataset CSVs, SQLite databases, Checkpoints, memory stores, audit data, traces
  and evaluation output are excluded.
- `.env.example` contains configuration names and non-secret defaults only.

## Reproducibility

The public quickstart creates synthetic data locally when it is absent. The
application is verified against SQLite; PostgreSQL/pgvector remains an optional
migration path.

Required public checks:

```powershell
python -m unittest discover -s tests -q
python catalog\validate_catalog.py
python evals\validate_gold_questions.py
python evals\validate_sql_guard.py
python evals\validate_analysis_cases.py
python evals\validate_agent_routing.py
python evals\validate_streaming_cases.py
python -m evals.run_evaluation --mode fixture `
  --baseline evals\baselines\fixture_30.json
python -m pip check
```

## GitHub configuration still performed in the web UI

- Confirm repository visibility is Public.
- Enable private vulnerability reporting.
- Confirm the CI workflow succeeds on the public repository.
- Add repository description and topics.
- Create the `v0.1.1` release from `docs/RELEASE_NOTES_v0.1.1.md`.

## Explicit non-claims

- No production MCP server is enabled.
- No live PostgreSQL/pgvector deployment is claimed.
- Business metrics come from controlled synthetic data.
- Docker Compose configuration is validated, but image execution remains
  environment-dependent.
- Runtime verification proves available contracts, not independent business
  truth.
