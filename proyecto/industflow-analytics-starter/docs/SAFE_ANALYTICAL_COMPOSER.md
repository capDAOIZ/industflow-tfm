# Safe analytical composer

`analytical_query_plan_v1` expands natural-language coverage without allowing
Ollama or the user to submit MongoDB query text.

## Flow

1. Interpret a metric, grouping, period, comparison, and named entities.
2. Resolve line, station, product, and operation names against local data.
3. Validate the plan with a closed Pydantic contract.
4. Delegate exclusively to an approved read-only analytics tool.
5. Match current and previous-period groups and calculate observed differences.
6. Persist the plan, delegated tool, result, and evidence in the chat trace.

Unsupported combinations request clarification. In particular, the supplied
dataset does not reliably link step-level records to a line or shift, so those
filters are never guessed.

## Supported compositions

- production losses by defect, product, or creation station;
- failures, rework, and cycle time by step, station, or step-station,
  optionally filtered by an exact resolved product or operation;
- shift fulfillment filtered by named line and shift number;
- synthetic operator-support context by station or exact operation;
- explicit or relative periods and previous-period comparisons.

The local glossary is available from `GET /api/glossary?language=en|es`.

## Evaluation

`conversational_benchmark_v3` contains 279 cases:

- 100 development and compatibility cases;
- 179 held-out-style generalization cases;
- bilingual compositions, named entities, comparisons, follow-ups, ambiguity,
  typographical errors, and adversarial instructions.
