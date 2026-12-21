# Dukaan Sarthi · Night 5B Integration Contract

This contract defines how Night 5B (advanced Gemini reasoning, multi-step planning, and natural conversation) MUST integrate with the Night 5A foundation.

## Entry Points Night 5B Should Use

1. **Unified Routing**: Call `DEFAULT_COMMAND_SERVICE.process(...)` first. Only invoke an LLM when `cmd.allow_ai_fallback is True` AND `effective_ai_provider(...) == "gemini"`.
2. **Allowlisted Tools**: Discover permitted tools via `DEFAULT_TOOL_REGISTRY.list_tools(role)` (or `GET /api/assistant/tools`) and invoke strictly through `DEFAULT_TOOL_REGISTRY.execute(name, args, ctx, role, lang)`.
3. **Draft State Sync**: Sync active billing/khata drafts via `POST /api/assistant/draft` (or `context.set_draft(...)`) so server-side bound confirmations detect stale revisions automatically.
4. **Cancellation**: Wire any UI Stop / Escape / barge-in control to `POST /api/assistant/cancel` and increment the frontend `opSeq` guard.
5. **Typed Contracts**: Return structured `AssistantCommand` payloads (`request_id`, `operation_id`, `command_class`, `risk_category`, `execution_status`, `error_code`, `tool_name`, `message`).

## Hard Invariants Night 5B MUST NOT Bypass

- **Never** bypass `effective_ai_provider(configured, local_mode, submission_mode)`.
- **Never** forward negated commands, quoted speech, how-to questions, or cancellations to Gemini.
- **Never** trust an AI-produced or client-supplied `"role"` field — always derive role from `_current_role(http_req)`.
- **Never** allow `microphone`, `wake_word`, or conversational `"yes"` to confirm Risk Category 3 (`billing.clear`), 4 (financial writes), or 5 (owner high-risk actions).
- **Never** execute arbitrary SQL, shell commands, filesystem paths, or dynamic Python returned by an LLM.
- **Never** expose API keys, PINs, bearer tokens, or raw tracebacks (always pass error text through `scrub_sensitive_text()`).
- **Never** substitute today's forecast for tomorrow's forecast — always use `start_from_tomorrow=True` or read `res["tomorrow"]`.
