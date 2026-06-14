# Local conversational production assistant

The conversational layer turns verified analytics into a UI suitable for
non-technical users. It never allows an LLM to generate or execute MongoDB
queries.

## Architecture

1. Reject destructive instructions.
2. Route known safe intents deterministically and compose new analytical
   questions through `analytical_query_plan_v1`; plan remaining open questions
   with local Ollama through LangChain.
3. Validate the structured plan against the approved tool registry.
4. Execute at most three read-only tools.
5. Build the answer from verified tool results.
6. Optionally use Ollama to explain only those verified facts.
7. Persist the session, messages, run, plan, tool calls, and evidence.

The safe analytical composer supports named lines and stations, groupings,
relative periods, previous-period comparisons, and contextual follow-ups. It
never accepts MongoDB query text.

The primary model for open questions is `qwen2.5:3b`, with `qwen2.5:1.5b` and
the deterministic resolver as fallbacks. Known intents take the deterministic
fast path so the local demo remains responsive. Everything runs locally;
LangSmith and cloud services are not configured.

## Collections

- `_mip_chat_sessions`
- `_mip_chat_messages`
- `_mip_chat_runs`
- `_mip_chat_tool_calls`
- `_mip_chat_evaluations`

## API

- `POST /api/chat/sessions`
- `GET /api/chat/sessions/{session_id}`
- `POST /api/chat/sessions/{session_id}/messages`
- `GET /api/chat/runs/{run_id}`
- `POST /api/chat/runs/{run_id}/investigate`
- `POST /api/chat/evaluations`
- `GET /api/glossary`

The UI polls the run through `queued`, `interpreting`, `validating`,
`executing_tools`, `explaining`, and `completed`.

## Local run

```powershell
ollama pull qwen2.5:3b
ollama pull qwen2.5:1.5b
$env:MONGO_URI = "mongodb://localhost:27017/mip_demo"
.\.venv\Scripts\uvicorn.exe industflow_starter.api:app --reload
```

Open `http://127.0.0.1:8000`.

The versioned evaluation contains 279 bilingual cases, including a separate
179-case generalization split. It checks composed questions, ambiguity,
contextual follow-ups, destructive-instruction rejection, approved read-only
execution, numeric fidelity, and deterministic fallback. Technical evidence
remains collapsed until explicitly opened.

Local planning uses a compact prompt and strict per-model timeouts. If the
primary and fallback models do not complete structured planning within the
interactive latency budget, the deterministic resolver returns a controlled
answer instead of leaving the interface waiting.
