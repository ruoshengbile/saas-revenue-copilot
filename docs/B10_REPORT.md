# B10: Final Portfolio and Interview Package

Status: complete.

## Delivered

| Work package | Deliverable | Status |
|---|---|---|
| B10.1 | Chinese technical blog under `drafts/b10/` | Draft complete; publication pending |
| B10.2 | Architecture evolution and ADR-style decisions | Complete |
| B10.3 | Seven-class failure retrospective | Complete |
| B10.4 | Three/ten-minute narratives and 20-question mock interview | Complete |
| B10.5 | Chinese/English project resumes, narratives and portfolio landing page | Complete |
| B10.6 | Open-source release decision and private release-candidate preparation | Decision complete; public release deferred |

## B10.1 technical blog

The final draft is:

```text
drafts/b10/B10_1_TECHNICAL_BLOG.md
```

It covers the business problem, architecture, Text2SQL safety and repair,
authorization, analytics, ordered multi-analysis, optional MCP/pgvector
boundaries, evaluation, controlled failures and reproduction commands.

The article remains outside `docs/` and the public portfolio index until the
owner decides whether to publish it.

## B10.2 architecture evolution

`drafts/b10/B10_2_ARCHITECTURE_EVOLUTION.md` records:

- the B1-B9 decision timeline;
- deterministic routing over free-form orchestration;
- semantic result matching over strict column matching;
- read-only SQL plus AST authorization;
- per-action partial-success semantics;
- registry-based data sources;
- default-off optional integrations;
- technical debt and measurable upgrade triggers.

## B10.3 failure retrospective

`drafts/b10/B10_3_FAILURE_RETROSPECTIVE.md` provides a consistent RCA table and
one-minute case explanations for semantic mismatch, bounded repair and provider
failure. It also covers partial failure, unauthorized access, MCP failure and
pgvector cross-user risk.

Every row identifies symptom, detection, root cause, correction, regression
evidence and remaining risk.

## B10.4 mock interview

`drafts/b10/B10_4_MOCK_INTERVIEW.md` contains:

- a three-minute project introduction;
- a ten-minute demo sequence;
- a whiteboard multi-analysis state flow;
- twenty evidence-backed interview questions;
- focused SQL injection, authorization, cache isolation and partial-failure
  answers;
- a quantified answer to why the LLM should not yet orchestrate everything.

## B10.5 final resume and portfolio

Delivered:

- `drafts/b10/RESUME_PROJECT_CN.md`
- `drafts/b10/RESUME_PROJECT_EN.md`
- `docs/RESUME_BULLETS.md`
- `docs/RESUME_PROJECT_EXPERIENCE.md`
- `drafts/b10/PROJECT_NARRATIVES.md`
- `drafts/b10/PORTFOLIO_LANDING.md`
- `drafts/b10/PORTFOLIO_PACKAGE.md`

The Chinese and English project resume pages use the same metrics and separate
verified implementation from optional deployment paths. Personal details and
prior employment remain deliberately outside these project-only pages.

## B10.6 open-source decision

`docs/B10_6_OPEN_SOURCE_DECISION.md` records that public release is deferred.
The project has contribution/security guidance, a CI workflow and draft/secret/
runtime-data ignore rules, but no license or public remote is created without
an explicit owner decision.

This is the correct status for an optional release gate: not published, not
claimed as published, and prepared for review.

## Verification baseline

```text
unit and integration tests: 127/127
Gold questions: 30/30 semantic result match
analysis cases: 5/5
routing cases: 6/6
streaming cases: 6/6
SQL guard cases: 12/12
catalog: 8 tables, 43 columns, 5 metrics
source function docstrings: 307/307
```

Key controlled results:

```text
MA6 MRR forecast: MAPE 6.94%, 2026-10 through 2026-12
APAC 2026-07 churn anomaly: 7 events, Critical
2026-09 MRR change: -30,020
Enterprise contribution: -29,446, 98.1% coverage
```

## Explicit boundaries

- No dataset regeneration was required for B10.
- The technical blog is unpublished.
- No production MCP server is enabled.
- No live PostgreSQL/pgvector deployment is claimed.
- Docker Compose configuration is validated, but image execution remains
  environment-dependent.
- The repository has not been publicly released and no license has been chosen.
