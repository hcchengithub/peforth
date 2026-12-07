# One-shot Model Alias Words Specification

## Status and scope

This document specifies the purpose and runtime contract of peforth's single-turn model alias words, such as `luna:`, `terra:`, and `gemini:` (derived from configured `providers.yaml` profiles). It is separate from any isolated prompt-adapter specification: these words select a model for a mainstream conversation task; they are not isolated sub-agent commands.

## Purpose

peforth normally uses the user's preferred economical default model (for example, `openai-gpt-6-luna`). When the user wants a stronger or different model to inspect the current issue, they should be able to say so directly with one explicit alias command. That model answers using the **existing main conversation context** for this one user task. When the task completes, later tasks return to the unchanged active/default model.

The aliases provide a low-friction, explicit handoff of the current task—not a persistent provider change, not role-play, and not an isolated sub-agent. They preserve user control over model choice while balancing cost, capability, and conversational continuity.

## User-visible contract

A user may write, for example (in Forth mode or directly in `chat>` mode without a leading `/`):

```forth
terra: Please review the current issue and challenge Luna's diagnosis.
gemini: Give your view of the proposal above.
```

The alias:

1. selects the model associated with that alias for this task only;
2. responds in the active mainstream conversation, with its available prior context;
3. streams the answer as the response to that task;
4. leaves the persistent active/default provider unchanged;
5. plays `nokia2` only when elapsed time is greater than the facade's `nokia2_after_seconds` threshold (30 seconds by default).

A request such as "use Terra for all future tasks" is a persistent provider change and belongs to `provider`, not a one-shot alias. `subagent:` is for isolated work that does not need the main conversation history and is not interchangeable with these aliases.

## Two Forth words per model

For each configured single-token model alias `model:`, registration creates a pair:

### Stack-level model word: `(model)`

```text
( prompt stream? -- [response] )
```

This word is for Forth composition and AI-directed calls. It stores the profile key in its created-word body. Its runtime is deliberately factored through the existing primitives:

```forth
@ (with-model) (ai)
```

It receives the prompt and stream flag on the data stack, consumes the stored profile through `(with-model)`, and uses the common mainstream `(ai)` implementation. It has no user-interface parsing or chime responsibility.

### User-facing model alias: `model:`

```text
( <prompt> -- )
```

This word is an immediate TIB-parsing facade for the user's complete remaining prompt. Its created-word body stores the execution token of `(model)`. It parses the prompt, streams through that stack-level model word, measures the whole task duration, and plays `nokia2` only when the configured threshold is exceeded. It does not set a persistent provider.

## `with-model` input-channel contract

The input channel is explicit; one word must not heuristically guess between TIB and TOS:

- `(with-model) ( model-str -- )` is the stack-level primitive. It accepts only a non-empty string on TOS, stores it as the one-shot model option, and does not inspect or consume TIB.
- `with-model ( <model-token> -- )` is the user-facing parser. It reads exactly the next model token from TIB and delegates that value to `(with-model)`. It does not pop an unrelated TOS value.

The one-shot model option is consumed by the next AI task and reset by the existing AI turn lifecycle. It is not a replacement for `provider` and must not mutate persistent provider configuration.

## Factory and registration contract

At load time, an inline `<py> ... </py>` registration block in `ai.f` obtains the supported first single-token aliases and profiles from provider configuration without leaving a one-shot registration word in the Forth dictionary. For every registered pair, the factory must:

- create `(model)` with the profile string as its body and the runtime `@ (with-model) (ai)`;
- create `model:` with the `(model)` execution token as its body;
- mark `model:` immediate so its prompt parser runs at the TIB boundary;
- attach accurate help/comments to both words, documenting purpose, stack/TIB channel, current-context behavior, one-task scope, restoration of the active/default provider, subagent distinction, and the >30-second chime behavior;
- preserve the profile identity in dictionary metadata without rewriting or prepending synthetic model-identity text to the user's prompt;
- avoid per-model copies of model-setting or AI transport logic.

All model aliases use the same two factories. Only the alias name and configured profile differ.

## Runtime model-switch turn context

OpenAI-compatible Chat Completions APIs use the top-level `model` field solely for server-side routing, and `_http_chat_stream` strips non-standard message metadata (`provider`, `model`, `timestamp`) for cross-provider schema compliance. As a result, a model cannot reliably infer its own active identity or which model answered the prior turn from API fields or message metadata alone.

To keep model identity accurate without polluting history or breaking prompt caching, the common stateless AI turn entry (`_stateless_turn_loop`) owns a single, uniform turn-context injection rule:

1. **Previous-model lookup**: After resolving the current turn's actual `(provider, model)` and before appending the new user message, inspect the active mainstream conversation history backward to find the most recent completed assistant turn's recorded `(provider, model)` metadata. Do not infer the previous model from the persistent active/default provider (the previous turn may itself have been a one-shot override), and do not recompute it from intermediate tool-call assistant messages within the same turn.
2. **Uniform trigger**: Inject a concise transient turn-context note whenever the current turn's resolved `(provider, model)` differs from the previous completed assistant turn's `(provider, model)`. This single invariant applies uniformly to every transition without special cases:
   - one-shot aliases (`terra:`, `gemini:`, etc.);
   - explicit `with-model` / `(with-model)` overrides;
   - persistent `provider` switches;
   - returning to the default/previous model on the turn immediately following a one-shot override (so the resumed model knows the prior turn was handled by another model and control has returned to it).
   - If the conversation has no prior completed assistant turn (first turn) and is not a one-shot override, no switch note is injected. If a one-shot override occurs with no prior model metadata, report the previous model as `unknown` rather than guessing.
3. **Cache-safe, history-clean, provider-portable delivery**:
   - **Never modify `messages[0]` (the system prompt)** for per-turn model identity; mutating the prefix invalidates prompt caches on long sessions.
   - **Never mutate the persisted user prompt or conversation history** (`messages` or diagnostics prompt records); apply the note only to the transient outbound request copy (`outbound_messages`) sent to `_http_chat_stream`.
   - **Attach to the outbound copy of the current turn's user message** (rather than inserting a mid-conversation `system` role message, which some OpenAI-compatible gateways reject).
   - Record `"turn_context_note"` as a separate metadata field in diagnostics (`turns.metadata_json`, `http_request_started`, and `/with-timeline ai-context` reconstruction) for observability without altering persisted user content.
   - Keep the note to a single concise factual line, for example:
     `[Turn context: previous assistant=<prev_provider> | <prev_model>; current responding model=<curr_provider> | <curr_model>.]`
     (appending `One-shot override; default model resumes on the next turn.` when the turn is a one-shot override).

## Design constraints

- Reuse `(with-model)` and `(ai)`; do not directly mutate `ai_pending_turn_options` in a model alias runtime.
- Preserve the active mainstream conversation context and normal `(ai)` history behavior.
- Do not invoke `(subagent)` for a user-requested model handoff that needs previous conversation.
- Do not call `provider` for a one-task override.
- Keep stack-level composition deterministic: `(with-model)` only consumes TOS; the TIB facade only parses TIB.
- The user-facing alias owns its UX timing/chime; the model-specific stack word stays quiet and composable.
- Model-switch turn context must be produced centrally by `_stateless_turn_loop` from resolved runtime routing and history metadata—never hardcoded per alias word, never persisted into user message history, and never injected by mutating `messages[0]`.
- Keep help/comment aligned with executable definitions. Runtime behavior is authoritative if documentation and code diverge; fix the mismatch rather than documenting around it.

## Acceptance tests

Tests should verify:

1. Every configured single-token model alias has both `(model)` and `model:` words with the expected profile and core-word execution-token bodies.
2. The inner word calls `(with-model)` followed by `(ai)` and does not call a sub-agent or prepend identity text.
3. `(with-model)` consumes a model string from TOS without consuming TIB; `with-model` reads TIB without popping an unrelated TOS value.
4. A user-facing alias uses the configured model for one mainstream task, preserves the current context, and subsequent turns use the original active/default provider.
5. The facade does not chime at or below 30 seconds and does chime above the threshold.
6. Existing `provider` persistent switching and `subagent:` isolation behavior remain unchanged.
7. `see (model)` and `see model:` show accurate help/comments and their created-word bodies.
8. When a turn's resolved `(provider, model)` differs from the previous completed assistant turn—whether via alias, `with-model`, persistent `provider` switch, or returning to the default model after a one-shot turn—the outbound request attaches the transient turn-context note to the outbound user message copy without inserting a mid-conversation `system` message.
9. When consecutive turns use the same `(provider, model)` with no override, no switch note is injected.
10. Persisted conversation `messages`, diagnostics prompts, and `messages[0]` (system prompt) remain unmodified by the transient turn-context injection; `/with-timeline ai-context` surfaces `turn_context_note` as separate metadata on switched turns; and multi-step tool calls within one turn preserve the same previous-model attribution.
