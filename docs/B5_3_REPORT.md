# B5.3: Streamlit Evidence UI

## Goal

Turn the API event stream into a usable business-analysis interface that shows
the answer together with its route, SQL, result rows, analysis evidence and
chart. The UI must recover thread history without owning Agent execution.

## OpenChatBI reference boundary

- OpenChatBI consumes Graph updates directly inside Streamlit and maintains a
  GraphManager in session state.
- It loads persisted history from the checkpointer and converts it into chat
  messages.
- It uses a Plotly visualization DSL for line, bar, pie and table figures.

The SaaS MVP uses a cleaner boundary:

```text
Streamlit UI -> FastAPI NDJSON -> main Agent
             -> FastAPI history -> checkpoint
```

The UI does not import the Agent Graph or open SQLite Checkpoint tables.

## UI components

### API client

`ui/api_client.py`:

- calls `/health`;
- streams `/chat/stream` NDJSON;
- loads `/threads/{thread_id}/history`;
- rejects malformed or non-object NDJSON rows with `ApiClientError`.

### Charts

`ui/charts.py` keeps only the charts required by the SaaS domain:

- forecast line;
- actual versus robust-expected anomaly series with flagged points;
- MRR attribution bar chart for the primary dimension;
- basic SQL result line/bar chart when the second column is numeric.

This intentionally avoids OpenChatBI's full visualization DSL in the first UI.

### Page

`ui/app.py` provides:

- API URL and thread ID settings;
- new-thread and history-reload controls;
- API health check;
- streamed route and step status;
- expandable evidence for SQL, rows, analysis and errors;
- restored thread history after a page rerun;
- analysis chart generated from the latest structured event.

## State boundary

Streamlit session state stores only UI state:

```text
api_url
thread_id
loaded_thread
messages and rendered events
```

Conversation truth remains in the FastAPI SQLite Checkpointer.

## Failure paths

- API offline: warning at history load and an explicit assistant error.
- Invalid NDJSON: parsing error shown in the conversation.
- Analysis/SQL error event: rendered as an error and final status is failed.
- No chartable data: no figure is rendered.
- Missing numeric SQL column: result table remains visible without a chart.

## Commands

Start both services with one command:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_dev.ps1
```

Manual two-terminal startup:

```powershell
# Terminal 1
$env:SAAS_CHECKPOINT_DB = "$env:TEMP\saas-checkpoints.sqlite"
uvicorn api.app:app --port 8000

# Terminal 2
$env:SAAS_API_URL = "http://127.0.0.1:8000"
streamlit run ui/app.py
```

## Verification

```text
UI/API client/chart/AppTest: 13/13
UI -> API forecast integration:
  chat messages: 2
  Plotly charts: 1
  page exceptions: 0
```

## Limitations

- Restored history shows question and final answer; chart evidence is retained
  only in the active UI session.
- The UI accepts analysis and SQL responses from the configured API.
- Authentication and user-level ownership remain deployment hardening scope.
- Context compaction and follow-up-context resolution remain B5.4.
