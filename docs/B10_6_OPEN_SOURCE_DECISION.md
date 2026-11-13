# B10.6: Open-Source Release Decision

## Decision

As of 2026-11-13, public open-source release is **deferred**.

The project is being prepared as a private release candidate, but it is not
published to a public remote. No license has been selected, no public security
contact has been established and the technical blog remains an unpublished
draft under `drafts/`.

This is a deliberate decision, not an unfinished implementation claim. B10.6 is
optional and its release gate has been evaluated explicitly.

## Why release is deferred

1. The owner has not decided whether the technical narrative should be
   published.
2. Selecting a license changes the legal terms under which others may use,
   modify and distribute the project; it requires an explicit owner decision.
3. A public repository needs a working private vulnerability-reporting channel.
4. The Docker Compose configuration is validated, but the image build has not
   been executed on this host because a Docker Linux engine was unavailable.
5. The project contains internal handoff and tutor documents with local
   workspace paths that should not be part of a public release without a
   release-specific review.

## Release-preparation completed

- Added repository contribution and security guidance.
- Added a continuous-integration workflow for deterministic checks.
- Added `drafts/` and local-agent/tooling directories to ignore rules so an
  unpublished article is not accidentally committed.
- Updated `.dockerignore` to exclude drafts and development tooling.
- Removed quickstart dependence on one absolute Windows workspace path.
- Replaced Compose's default zero cost with an unconfigured empty value.
- Added final portfolio, resume, narrative, architecture-evolution and failure
  retrospective materials.

## Required owner decisions before public release

- Choose a license and add the corresponding `LICENSE` file.
- Decide whether the B10 publication bundle under `drafts/b10/`, including the
  technical blog, architecture story, failure retrospective, interview,
  resumes and portfolio pages, is published, revised or kept private.
- Provide the public repository owner and private security-reporting channel.
- Decide whether `docs/HANDOFF.md`, `docs/TUTOR_PROMPT.md`,
  `docs/NEW_THREAD_PROMPT.md` and other internal workflow documents remain in
  the public tree or move to a private operations repository.
- Run the GitHub Actions workflow on the destination remote and fix
  environment-specific failures.
- Build and smoke-test the Docker image on a host with a running Docker engine.

## Release acceptance checklist

```text
[ ] license selected and reviewed
[x] secrets and local runtime databases ignored
[x] unpublished drafts excluded from default commit scope
[x] .env.example contains names only
[x] deterministic test workflow defined
[ ] workflow executed on public remote
[ ] private vulnerability-reporting channel enabled
[x] README quickstart no longer requires this machine's absolute path
[ ] Docker image built and smoke-tested
[ ] publication decision made for the technical blog
```

## Current public-facing claim

The safe current description is:

> A locally verified and reproducible private portfolio project. MCP discovery
> and pgvector adapters are implemented but disabled by default and have not
> been deployed. PostgreSQL/pgvector remains an optional migration path.

No repository, package or application archive has been published by this task.
