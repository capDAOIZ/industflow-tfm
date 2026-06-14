# Semantic Natural-Language Access v4

The conversational system keeps the existing read-only safety boundary and adds
local semantic capability retrieval before bounded Ollama planning.

## Runtime flow

1. Reject destructive instructions and raw MongoDB syntax.
2. Resolve known questions and follow-ups deterministically.
3. Retrieve the closest approved capabilities with local `nomic-embed-text`
   embeddings and a lexical fallback.
4. Execute only validated `analytical_query` plans or approved read-only tools.
5. Ask for clarification when confidence is insufficient.
6. Use Qwen only after deterministic and semantic routing cannot safely decide.

Semantic examples are stored in `_mip_semantic_examples`; resolution traces are
stored in `_mip_query_resolution_runs`. Embeddings propose capabilities and can
never execute database queries.

## New metrics

- `first_pass_yield`: completed steps that are correct on their first recorded attempt.
- `production_output`: completed product counts grouped by approved dimensions.
- `downtime_proxy`: an estimate from recorded workshift downtime intervals. It is
  explicitly presented as a proxy rather than a direct machine-state measurement.

Questions may safely decompose into at most three validated analytical plans.

## APIs and evaluation

```text
GET  /api/chat/capabilities
GET  /api/chat/capabilities/search?question=...
POST /api/evaluations/conversational-v4
GET  /api/evaluations/conversational-v4/latest
```

`conversational_benchmark_v4` contains 500 frozen cases and is included in the
full TFM evaluation. Human usability evidence remains a real-participant task
and cannot be generated automatically.
