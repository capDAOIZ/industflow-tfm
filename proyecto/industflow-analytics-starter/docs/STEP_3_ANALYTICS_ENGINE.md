# Step 3: extensible analytics engine

The analytics engine is the shared read-only capability layer for future
observers, agents, reports, APIs, and user questions. Its implementation lives
in `industflow_starter/analytics.py`.

## Tool contract

Every tool:

- has a stable name, description, and parameter contract;
- validates dates, identifiers, sample sizes, dimensions, and result limits;
- limits date ranges to at most 366 days;
- limits returned rows to at most 100;
- validates the aggregation pipeline as read-only before execution;
- enforces a configurable server-side query timeout (`MIP_QUERY_TIMEOUT_MS`,
  default `120000`);
- uses the Step 2 eligibility rules;
- returns rows, normalized parameters, evidence metadata, and warnings.

The engine deliberately returns structured evidence rather than generated
natural-language explanations. Interpretation belongs to later roadmap steps.

## Commands

List available tools:

```powershell
.\.venv\Scripts\mip.exe tools
.\.venv\Scripts\mip.exe tools --json
```

Run a tool:

```powershell
.\.venv\Scripts\mip.exe analyze production_loss_ranking `
  --param dimension=defect_code --param limit=10

.\.venv\Scripts\mip.exe analyze cycle_time_anomalies `
  --param dimension=step_station --param min_samples=50 --param limit=10 `
  --json
```

Programmatic callers can pass a JSON object through `--params` or call
`run_tool(db, name, parameters)` directly. Repeated `--param key=value` is the
recommended interactive PowerShell form.

## Initial tools

| Tool | Purpose | Main dimensions |
| --- | --- | --- |
| `production_loss_ranking` | Rank completed NOK products | defect, product type, creation station |
| `shift_performance` | Compare observed shift fulfillment | line, shift number, period |
| `step_failure_ranking` | Locate completed NOK step concentration | step, station, step-station |
| `step_rework_rate` | Locate repeated-attempt concentration | step, station, step-station |
| `cycle_time_anomalies` | Locate long-tail cycle-time groups | step, station, step-station |

### Cycle-time anomaly signal

The initial anomaly score is:

```text
tailRatio = p95 operational cycle time / p50 operational cycle time
```

Only groups meeting `min_samples` are considered. A high ratio is evidence of
an unstable long tail and a reason to investigate. It is not evidence of a
specific cause.

## Extension pattern

To add a tool:

1. Implement a function accepting `(db, raw_parameters)`.
2. Normalize and validate all parameters.
3. Build a bounded aggregation pipeline.
4. Execute through `execute_pipeline`, which enforces read-only behavior.
5. Return a `ToolResult` with evidence and warnings.
6. Register a `ToolDefinition` and function in `TOOLS`.
7. Add unit and integration tests.

The future observer and agent must call `run_tool`; they must not bypass the
registry to execute untracked analytics.

The registered path is logically read-only. A separate MongoDB credential with
server-enforced read-only permissions remains required before exposing an agent
or external API to untrusted input.

## Completion contract

Step 3 is complete when:

- tools are parametrized by useful dimensions and time ranges;
- inputs and outputs have stable contracts;
- write stages and unbounded results are rejected;
- ranking, comparison, rework, failure, and anomaly tools work on real data;
- every result contains evidence and limitations;
- unit and integration tests protect the engine.
