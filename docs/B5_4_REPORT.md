# B5.4: Conversation Context Compaction

## Goal

Keep planner context bounded during long conversations while preserving full
turn history in the Checkpoint. Recent follow-up questions must still have
enough prior context to be routed correctly.

## OpenChatBI reference boundary

- `ContextConfig` defines token, recent-message and output-compression limits.
- `ContextManager` first estimates context size, compresses historical tool
  output, then summarizes older history while keeping recent messages.
- OpenChatBI generates summaries with its configured LLM.

The SaaS MVP uses deterministic summarization. This keeps routing and analysis
available offline and avoids adding provider failure as a context-management
failure mode.

## Context contract

Full history remains in the Checkpoint. A derived context snapshot contains:

```text
summary
recent_turns
omitted_turn_count
estimated_tokens
compacted
rendered
```

Default policy:

```text
maximum planner context: 3,000 estimated tokens
recent turns retained:    4
summary maximum:          5,000 characters
turn excerpt maximum:     500 characters
estimate:                 approximately 4 characters per token
```

The rendered planner context is hard-truncated at the configured character
budget. Full audit history is never deleted by compaction.

## Follow-up handling

Short follow-up patterns such as:

```text
What about by region?
And the next 6 months?
那按地区看呢？
```

are combined with the bounded prior context into an `effective_question`.
Current-question values take precedence: a follow-up asking for six months does
not inherit the previous three-month horizon.

## API history metadata

`GET /threads/{thread_id}/history` now includes:

```json
{
  "context": {
    "compacted": true,
    "estimated_tokens": 1920,
    "omitted_turn_count": 17,
    "recent_turn_count": 4
  }
}
```

## Failure behavior

- Compaction does not call an external model.
- Oversized context is truncated deterministically.
- Full Checkpoint history remains available even when planner context is
  compacted.
- Empty or short histories do not create a summary.

## Verification

```text
context tests: 3/3
main-agent follow-up tests: 2/2
unit tests: 74/74
```

## Commands

```powershell
python -m unittest tests.test_context tests.test_main_agent -v
```

## Limitations

- The character-based token estimate is coarse.
- Deterministic summaries preserve decisions and key outcomes, not every
  nuance of older conversation.
- Prompt-injection filtering for persisted conversation text remains a later
  production-hardening concern.
