# Architecture

![Architecture](../assets/architecture.svg)

## Component view

```mermaid
flowchart LR
    UI[Streamlit UI] -->|NDJSON + thread_id| API[FastAPI]
    API --> AGENT[Main Agent]
    AGENT --> SQL[Text2SQL Graph]
    AGENT --> ANALYZE[data_analysis Tool]
    SQL --> VERIFY[Runtime Result Verifier]
    ANALYZE --> VERIFY
    VERIFY --> AGENT
    ANALYZE --> SOURCES[Data Source Registry]
    SQL --> DB[(Read-only SaaS SQLite)]
    SQL --> LLM[DeepSeek Provider]
    SOURCES --> DB
    SOURCES --> CSV[(Raw CSV Inventory)]
    AGENT -. optional .-> MCP[Allowlisted MCP Tools]
    API -. optional .-> VECTOR[(PostgreSQL + pgvector Memory)]
    API --> CHECKPOINT[(Conversation Checkpoint)]
    API --> MEMORY[(User Long-Term Memory)]
    API --> TRACE[(Trace + SQL Audit)]
```

## Request sequence

```mermaid
sequenceDiagram
    participant U as Streamlit
    participant A as FastAPI
    participant G as Main Agent
    participant T as Text2SQL / Analysis
    participant S as SQLite

    U->>A: POST /chat/stream {question,thread_id,user_id}
    A->>A: validate + memory recall + request_id
    A->>G: graph.stream(input, checkpoint config)
    G->>T: route request
    T->>S: read business data / state
    T-->>G: structured result
    G->>G: deterministic result verification
    G-->>A: route / sql / rows / analysis / verification / final
    A-->>U: NDJSON events
    A->>S: trace + SQL audit
```

## State boundaries

| State | Owner | Lifetime |
|---|---|---|
| Trace events | FastAPI | one request |
| Conversation turns | SQLite Checkpointer | one thread |
| Verification report | Main Agent | one turn |
| User preferences/facts | SQLite Store | across threads for one user |
| Long-term business data | SaaS SQLite | project lifetime |

## Why the boundaries matter

- The UI has no database or provider credentials.
- The main graph owns routing and tool execution.
- Text2SQL owns SQL generation, safety, repair and execution.
- Analysis tools are deterministic and independent of the LLM.
- The runtime verifier checks contracts without modifying tool evidence.
- Analysis source ids resolve through a registry; arbitrary paths are rejected.
- MCP and pgvector are optional boundaries and are disabled without config.
- Checkpoint history is not mixed with user long-term memory.
- Trace/audit records correlate requests without replacing Checkpoint state.

## Trust and failure boundaries

```text
invalid input      -> HTTP validation error
provider failure   -> no SQL execution; classified separately
unsafe SQL         -> blocked before execution
SQL execution fail -> bounded repair; last error surfaced
analysis failure   -> structured tool error, no fabricated answer
contract failure   -> verification=inconsistent; evidence remains visible
```

## Current scale

```text
8 business tables
43 catalog columns
5 semantic metrics
30 Gold questions
4 analysis workflows
2 registered data sources
135 automated tests
```
