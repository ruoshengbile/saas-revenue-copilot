# B5.5: Explicit Long-Term Memory

## Goal

Store user preferences and facts across conversation threads without mixing
them with short-term checkpoint history.

## Design

The MVP uses an explicit memory model:

- memory is created through an API/UI action;
- each record belongs to `("memories", user_id)`;
- records contain text, category and timestamps;
- duplicate text/category pairs are deduplicated;
- at most five relevant records and 1,500 context characters are injected;
- short-term conversation history remains in the Checkpoint.

This avoids automatic profile extraction and embedding dependencies in the
first implementation.

## Storage

```text
data/checkpoints.sqlite  conversation state and turns
data/memories.sqlite     cross-thread user memory
```

`SAAS_MEMORY_DB` overrides the memory database path.

## API

```text
GET    /users/{user_id}/memories
POST   /users/{user_id}/memories
DELETE /users/{user_id}/memories/{key}
```

Create request:

```json
{
  "content": "Default to APAC unless another region is named.",
  "category": "preference"
}
```

`POST /chat/stream` accepts a `user_id`. Relevant memory is attached before the
current question for Text2SQL and analysis reasoning. Router classification
uses current and recent conversation context, preventing a memory record from
silently changing the requested analysis type.

## UI

The Streamlit sidebar includes:

- user ID;
- save preference/fact;
- load memories;
- display categories and content;
- delete by memory key.

## Failure paths

- Empty or oversized memory: HTTP 422.
- Duplicate memory: returns the existing record.
- Delete unknown key: HTTP 404.
- Invalid user ID: HTTP 422.
- API/store unavailable: UI shows a client error.

## Verification

```text
memory store tests: 3/3
memory API test: 1/1
memory UI-client test: 1/1
```

## Limitations

- Memory is user-supplied; there is no LLM extraction.
- Retrieval is lexical rather than embedding-based.
- `user_id` is not authenticated and must be tied to real identity before
  production deployment.
- Persisted memory text must be treated as untrusted data, not instructions.
