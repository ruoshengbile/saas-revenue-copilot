# B9.2: MCP and Multi-Source Adapters

## Goal

Add configuration-driven external tool discovery and explicit data-source
routing without accepting arbitrary connection strings from a user prompt.

## OpenChatBI comparison

OpenChatBI's MCP module builds a `MultiServerMCPClient`, loads all tools,
prefixes their names with `mcp_`, and optionally wraps async tools for sync
graphs. The tools are then bound to the main LLM tool-calling node.

The SaaS project keeps configuration-driven discovery and the `mcp_` namespace,
but adds:

- an explicit tool allowlist;
- a bounded timeout and maximum discovered-tool count;
- no mutation of the caller's original tools;
- structured discovery errors;
- lazy loading of the optional MCP package.

This project does not bind external tools to a free-form LLM tool loop yet.
MCP discovery is an adapter boundary; deterministic SaaS analysis remains the
default execution path.

## MCP contract

Configuration lives in `catalog/mcp_servers.yaml`:

```yaml
version: 1
servers:
  - name: analytics
    transport: streamable_http
    url: http://127.0.0.1:9000/mcp
    timeout_seconds: 10
    allowed_tools: [search_metrics]
```

`discover_mcp_tools` returns:

```text
status = disabled | empty | success | error
tools
errors
skipped_tools
```

No server is enabled by default. The real client imports
`langchain-mcp-adapters` lazily; tests use an injected fake client.

## Multi-source contract

`catalog/data_sources.yaml` registers named sources:

```text
saas_sqlite         read-only analytics SQLite
saas_csv_inventory  raw CSV inventory and column discovery
```

Analysis requests carry `source_id`. The registry resolves only known source
ids and requires the `analysis` capability for SQLite workflows. Users cannot
submit a raw path or DSN through an analysis request.

`AccessPolicy.allowed_sources` provides a second source-level allowlist.
CSV sources are deliberately not presented as queryable MRR databases.

The API exposes non-secret source metadata:

```text
GET /data-sources
GET /data-sources/{source_id}/inventory
```

## Failure paths

- Unknown source id: structured permission error.
- CSV source used for analysis: source lacks analysis capability.
- Disallowed source: main-agent authorization rejects before tool execution.
- Missing MCP dependency: structured discovery error when explicitly enabled.
- MCP timeout/client failure: no external tool is executed.
- MCP tool outside the allowlist: omitted and listed in `skipped_tools`.

## Verification

- unit and integration tests: 127/127 overall
- Source registry path and inventory contracts.
- Registered SQLite analysis through `source_id`.
- Source-policy rejection before execution.
- MCP allowlisting, prefixing, timeout/error isolation and disabled state.

## Limitations

- No production MCP server is enabled in this repository.
- The optional MCP packages are declared but are not used in offline tests.
- External MCP tools are not yet routed through the deterministic main graph.
- CSV data sources support discovery/sampling contracts, not the current MRR
  analysis SQL.
