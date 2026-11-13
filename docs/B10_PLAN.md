# B10: Final Portfolio and Interview Package

Status: complete.

## Current baseline

The SaaS Revenue Copilot project is complete through B9.

```text
unit and integration tests: 127/127
Gold questions: 30/30
analysis cases: 5/5
routing cases: 6/6
streaming cases: 6/6
SQL guard cases: 12/12
source function docstrings: 307/307
```

Key verified results:

```text
MRR forecast: MA6, MAPE 6.94%, 2026-10 through 2026-12
Churn anomaly: APAC 2026-07, 7 events, Critical
MRR drop: -30,020
Enterprise plan contribution: -29,446, 98.1% coverage
```

## B10.1 Technical blog

Produce a publishable Chinese technical article covering:

- the business problem and requirements;
- the architecture from Text2SQL through analysis workflows;
- SQL safety, repair, confidence gating, authorization and audit;
- ordered multi-analysis, partial success and continuation;
- source registry, optional MCP and optional pgvector boundaries;
- the 30 Gold questions, 127 tests and key business results;
- at least three failure cases and their remediation;
- verified capabilities, limitations and reproducibility commands;
- one architecture figure.

Acceptance: a reader can understand the design and run the main workflows
without reading the source code first.

Status: draft complete; publication decision pending. Deliverable:
`drafts/b10/B10_1_TECHNICAL_BLOG.md`. All B10 publication candidates are kept
under `drafts/b10/` until publication is approved.

## B10.2 Architecture evolution story

Document the B1-B9 decision timeline with:

- the problem introduced at each stage;
- alternatives considered;
- selected design and tradeoffs;
- resulting technical debt;
- triggers for future upgrades.

Include at least five ADR-style decisions:

1. deterministic routing over free-form orchestration;
2. semantic result matching over strict column matching;
3. read-only SQL plus AST authorization;
4. per-action partial-success semantics;
5. registry-based data sources rather than arbitrary DSNs.

Acceptance: every architecture change can be explained without relying only on
implementation details.

Status: complete. Deliverable: `drafts/b10/B10_2_ARCHITECTURE_EVOLUTION.md`.

## B10.3 Failure retrospective

Build a consistent RCA table covering:

- semantically wrong SQL that still executed;
- missing-column failures and bounded repair;
- LLM provider failures;
- partial failure in a multi-analysis turn;
- unauthorized region or data source;
- MCP timeout and tool allowlists;
- pgvector cross-user retrieval risk.

Each row should include symptom, detection method, root cause, correction,
regression test and remaining risk.

Acceptance: at least three failures can be explained in one minute each using
the structure "why it happened, how it was found, how recurrence is prevented."

Status: complete. Deliverable: `drafts/b10/B10_3_FAILURE_RETROSPECTIVE.md`.

## B10.4 Mock interview

Prepare and complete:

- a three-minute project introduction;
- a ten-minute architecture and product demonstration;
- twenty likely interview questions with evidence-backed answers;
- a whiteboard explanation of a multi-analysis state flow;
- focused Q&A on SQL injection, authorization, cache isolation and partial
  failure;
- a quantified answer to "why not let the LLM freely orchestrate everything?"

Acceptance: answers reference code, tests or measurements instead of only
general concepts.

Status: complete. Deliverable: `drafts/b10/B10_4_MOCK_INTERVIEW.md`.

## B10.5 Final resume and portfolio package

Produce:

- one-page Chinese and English resumes;
- five to six quantified project bullets;
- 30-second, two-minute and ten-minute project narratives;
- a portfolio landing page and reading order;
- architecture diagram, demo GIF and evaluation-report links;
- consistency review of every technical and numerical claim.

Acceptance: resume, portfolio and interview materials use the same metrics and
clearly distinguish verified implementation from optional migration plans.

Status: complete. Deliverables:

- `drafts/b10/RESUME_PROJECT_CN.md`
- `drafts/b10/RESUME_PROJECT_EN.md`
- `docs/RESUME_BULLETS.md`
- `drafts/b10/PROJECT_NARRATIVES.md`
- `drafts/b10/PORTFOLIO_LANDING.md`
- `drafts/b10/PORTFOLIO_PACKAGE.md`

## B10.6 Optional open-source release

If release is selected:

- add a license, contribution guide and security notes;
- validate `.env.example` and remove secrets/local absolute paths;
- verify clean-environment installation, tests and Docker Compose;
- add quickstart, evaluation results, limitations and optional MCP/pgvector
  configuration to the README;
- add CI for tests, Gold, SQL Guard, catalog and dependency checks.

Acceptance: a fresh clone can run the test suite and start locally without
relying on existing caches.

Status: decision complete; public release deferred. Deliverable:
`docs/B10_6_OPEN_SOURCE_DECISION.md`. Contribution and security guidance, CI
and release-candidate hygiene are prepared without selecting a license or
creating a public remote.

## Boundaries

- Do not regenerate the dataset.
- Do not re-explain B1-B3 foundations unless a question requires it.
- Keep semantic result matching as the primary SQL evaluation metric.
- Never use Gold SQL as a production fallback.
- Do not claim a live MCP server or live PostgreSQL/pgvector deployment.
