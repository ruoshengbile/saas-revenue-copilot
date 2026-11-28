# Security Policy

## Project status

This is a public portfolio software project, not a hosted production service.

## Reporting a vulnerability

Do not open a public issue for:

- exposed credentials or tokens;
- SQL Guard or AST-policy bypasses;
- unauthorized table, column, region or source access;
- cross-user checkpoint, memory or thread access;
- prompt-injection paths that can mutate data or expose another user's state.

Use the repository's private
[GitHub security-advisory channel](https://github.com/ruoshengbile/saas-revenue-copilot/security/advisories/new).
Do not disclose the issue publicly before it has been reviewed and coordinated.

## Supported scope

The current verified runtime is the local SQLite application with optional
Bearer authentication. MCP discovery and pgvector are default-off adapter
boundaries and have no claimed live deployment.

## Security model

- SQL must be one read-only `SELECT`/CTE statement.
- Application AST policy enforces tables, columns and the current region model.
- Data sources resolve through a registry; prompts cannot provide paths or DSNs.
- Analytics SQLite connections use read-only mode and `query_only`.
- Analysis checks required tables, regions and sources per action.
- Thread, memory and request identities must match the authenticated user.
- Audit records redact common credentials, emails and literals.
- Gold SQL is never a production fallback.
- Runtime verification never changes underlying evidence and does not label
  structural consistency as independent business truth.

## Known limitations

- Bearer tokens are environment-configured rather than an OIDC provider.
- Rate limiting and cache storage are process-local.
- Row policy currently assumes `accounts.region`.
- Audit and tracing use local files rather than a centralized backend.
- MCP and pgvector adapters are not deployed in the verified environment.

These limitations should be reviewed before exposing the application to
untrusted users or production data.
