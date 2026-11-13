# B5.2: FastAPI and Checkpoint Resume

## Goal

Expose the streaming main agent through FastAPI and persist conversation state
by `thread_id` so a completed turn can be recovered after the app is rebuilt.

## OpenChatBI reference boundary

- The API converts a request into Graph streaming events and returns NDJSON:
  `sample_api/async_api.py`.
- A GraphManager owns the checkpointer and compiled graph lifecycle:
  `sample_ui/async_graph_manager.py`.
- History is loaded with `graph.get_state/aget_state` using the same thread ID
  and converted into a UI-friendly representation:
  `sample_ui/history_loader.py`.

The SaaS MVP keeps the same principles but uses a synchronous `SqliteSaver`
and a smaller explicit runtime object.

## Endpoints

```text
GET  /health
POST /chat/stream
GET  /threads/{thread_id}/history
```

`GET /` returns a short service descriptor with links to FastAPI docs and the
default Streamlit UI address. The API and UI run on different ports:

```text
API:      http://127.0.0.1:8000
UI:       http://127.0.0.1:8501
API docs: http://127.0.0.1:8000/docs
```

Request:

```json
{
  "question": "Forecast MRR for the next 3 months",
  "thread_id": "demo-thread"
}
```

If `thread_id` is omitted, the API creates one and returns it in the
`X-Thread-Id` response header.

`POST /chat/stream` returns `application/x-ndjson`. Each line follows the
B5.1 event contract.

History response:

```json
{
  "thread_id": "demo-thread",
  "exists": true,
  "history": [
    {
      "turn_id": "turn-1",
      "timestamp": "...",
      "question": "...",
      "route": "data_analysis",
      "route_reason": "...",
      "status": "success",
      "answer": "...",
      "error": ""
    }
  ]
}
```

## State lifecycle

FastAPI lifespan opens one SQLite Checkpointer and builds one graph with that
saver. The runtime is held in `app.state` and cleaned up on shutdown.

The main graph now uses an additive `history` reducer. Every completed branch
routes through `record_turn`, which appends:

```text
turn_id, timestamp, question, route, route_reason, status, answer, error
```

The conversation state is not stored in a separate API-only dictionary.
Checkpointer state is the source of truth.

## Concurrency

A per-thread lock serializes writes and history reads for the same thread.
Different threads can proceed independently.

## Failure paths

- Missing runtime: HTTP 503.
- Invalid or path-like `thread_id`: HTTP 422.
- Unknown thread: HTTP 200 with `exists=false` and an empty history.
- Graph errors: B5.1 `error` event followed by `final`.
- Missing Text2SQL provider affects only Text2SQL routes.
- Checkpoint database parent directory is created at startup.

## Verification

```text
API/checkpoint tests: 7/7
main-agent routing tests: 6/6
streaming tests: 4/4
```

The checkpoint test closes the first FastAPI app, creates a new app against
the same SQLite path, and successfully reads the previous thread history.

## Commands

```powershell
uvicorn api.app:app --reload
python -m unittest tests.test_api -v
```

To place checkpoints outside the project or in a sandbox-writable directory:

```powershell
$env:SAAS_CHECKPOINT_DB = "$env:TEMP\saas-checkpoints.sqlite"
uvicorn api.app:app --reload
```

## Limitations

- The endpoint is synchronous inside each request; event production is
  incremental, but Text2SQL and analysis execution are blocking.
- History stores user-facing turn summaries, not complete internal tool state.
- Conversation context is persisted but is not yet used to resolve follow-up
  references; context compaction is B5.4.
- Authentication and per-user ownership remain deployment hardening work.
