# B8.1: Authentication and SQL Access Control

## Goal

Move from "the SQL is read-only" to "this authenticated user may read only
these tables, columns and regions".

## Authentication

The API supports optional bearer authentication:

```text
SAAS_AUTH_ENABLED=true
SAAS_AUTH_TOKENS={"demo-token":"apac_analyst"}
SAAS_POLICY_FILE=catalog/access_policy.yaml
```

Tokens map to named users. Tokens are compared with constant-time comparison.
When authentication is disabled, local development continues with the
requested user identity.

The Streamlit sidebar accepts an optional API token.

## Data policy

`catalog/access_policy.yaml` supports:

```yaml
allowed_tables:
  - accounts
  - subscriptions
denied_columns:
  accounts:
    - account_name
allowed_regions:
  - APAC
can_manage_memory: true
is_admin: false
```

The current example user can query APAC accounts and subscriptions but cannot
select `account_name`.

## SQL AST enforcement

After the existing read-only SQL guard, `sqlglot` parses the SQL as SQLite and:

- requires a SELECT/Union AST;
- extracts CTE-aware physical tables;
- blocks tables outside the allowlist;
- blocks denied columns, including `SELECT *`;
- requires an `accounts.region = ...` or `IN (...)` filter for row-restricted
  users;
- rejects unrestricted OR branches around region predicates.

Access validation runs both after initial SQL generation and after every repair.
The SQL never executes when access validation fails.

## Analysis enforcement

Deterministic analysis receives the same policy:

- required tables must be allowed;
- anomaly region must be allowed;
- global forecast and attribution are denied for region-restricted users until
  they have a region-filtered implementation.

This is intentionally conservative.

## Identity boundaries

- Request body `user_id` must match the authenticated token identity.
- Memory endpoints require matching user identity and memory permission.
- Thread history/trace access verifies the checkpoint owner.
- Admin users may cross scopes.

## Audit protection

SQL audit now masks string and numeric literals and redacts emails, bearer
tokens and API-key values. Audit files rotate at 5 MB with one backup file to
bound local storage growth.

## Verification

```text
authentication tests: pass
table/column/region AST tests: pass
unrestricted OR bypass tests: pass
cross-user memory/thread tests: pass
audit masking/rotation tests: pass
```

## Limitations

- Tokens are environment-managed, not an identity provider or OIDC flow.
- Row-level access currently expects `accounts.region`; arbitrary row policies
  would require a policy compiler.
- PostgreSQL row-level security is documented as a deployment hardening option,
  not implemented in this SQLite MVP.
