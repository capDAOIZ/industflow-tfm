# Step 4: persistent observer and structured findings

The observer moves the system from manual analysis to scheduled, persistent
observation. Its implementation lives in `industflow_starter/observer.py`.

## Operating model

```text
ProductionDataSource snapshot
  -> compare source token with checkpoint
  -> run registered Step 3 analytics tools
  -> apply explicit signal thresholds
  -> create structured finding candidates
  -> prioritize by impact x confidence x novelty
  -> upsert by stable fingerprint
  -> persist run and checkpoint
```

The observer calls only `run_tool` from the registered analytics engine. It
does not construct or execute direct production-data queries outside the source
snapshot abstraction.

## Commands

Run one cycle:

```powershell
.\.venv\Scripts\mip.exe observe run
```

Run even when the source token has not changed:

```powershell
.\.venv\Scripts\mip.exe observe run --force
```

Run scheduled cycles:

```powershell
.\.venv\Scripts\mip.exe observe loop --interval 300
.\.venv\Scripts\mip.exe observe loop --interval 1 --cycles 2
```

Inspect state and findings:

```powershell
.\.venv\Scripts\mip.exe observe status
.\.venv\Scripts\mip.exe observe findings --limit 20
.\.venv\Scripts\mip.exe observe findings --json
```

## Source abstraction and checkpoints

`MongoProductionDataSource` currently observes:

- product event and modification watermarks;
- step event and modification watermarks;
- workshift event and modification watermarks;
- non-deleted document counts.

These values create a stable source token. If the token matches the persisted
checkpoint, a normal cycle returns `no_changes` and performs no analytics.

The observer analyzes a configurable rolling window:

| Variable | Default | Purpose |
| --- | --- | --- |
| `MIP_OBSERVER_INTERVAL_SECONDS` | `300` | Default scheduled-cycle interval |
| `MIP_OBSERVER_LOOKBACK_DAYS` | `30` | Analysis window ending at latest source event |

The `ProductionDataSource` protocol allows the Mongo snapshot implementation to
be replaced later by Change Streams, CDC, or incremental bundle deliveries
without changing findings, persistence, or analytics tools.

## Persistence

Observer metadata is stored separately from production collections:

| Collection | Purpose |
| --- | --- |
| `_mip_observer_runs` | execution status, source snapshot, tools, counts, errors |
| `_mip_observer_checkpoints` | last successfully processed source token |
| `_mip_findings` | deduplicated structured findings and evidence |

The observer writes only these internal collections. Analytics against
production collections remain read-only.

## Finding contract

Each finding contains:

- stable fingerprint;
- type, title, subject, and summary;
- severity and priority;
- impact, confidence, and novelty;
- source token and run identifiers;
- exact tool, parameters, evidence row, and limitations;
- first/last seen timestamps and seen count;
- lifecycle status, initially `open`.

The fingerprint is based on finding type and subject, not numeric values. This
allows an existing finding to be updated when its evidence changes without
creating duplicates.

## Initial signal rules

| Finding type | Initial trigger |
| --- | --- |
| `loss_concentration` | at least 15% of completed NOK products and at least 10 losses |
| `low_shift_fulfillment` | observed creating fulfillment below 80% |
| `step_failure_concentration` | at least 10 completed NOK step instances |
| `high_rework_signal` | rework signal at least 20% with at least 50 samples |
| `cycle_time_long_tail` | p95/p50 at least 10 with at least 50 samples |

These thresholds create investigation candidates. They do not prove causes.

## Deduplication and priority

Priority is calculated from impact, confidence, and novelty. A newly observed
finding has novelty `1.0`. A repeated finding is updated with novelty `0.5`,
incremented `seenCount`, and no duplicate document is created.

All Step 3 rankings have deterministic tie-breaking so repeated observation of
unchanged data produces the same candidate set.

## Failure behavior

- A failed cycle is persisted with `status=failed` and its error.
- The checkpoint advances only after a completed cycle.
- Scheduled loops continue after a failed cycle.
- A normal cycle with unchanged source data performs no tool executions.

## Completion contract

Step 4 is complete when:

- a scheduled cycle can run without user questions;
- source updates and unchanged source states are distinguished;
- findings are structured, prioritized, and evidence-backed;
- repeated findings update instead of duplicating;
- runs, failures, and checkpoints are persisted;
- the source implementation is replaceable;
- real-data integration tests verify first, unchanged, and forced cycles.
