# Step 6: Auditable memory and operational reports

Step 6 converts persisted findings and investigations into immutable,
reconstructable report snapshots.

## Report contract

Each report stores:

- explicit `shift`, `day`, or custom `period` boundaries;
- finding snapshots with original evidence and first/last-seen history;
- related findings and investigation history;
- investigation facts, hypotheses, limitations, prompt version, and model;
- recommendations phrased as investigation actions requiring owner validation;
- observer run, source token, prompt versions, models, and tool contracts;
- a SHA-256 integrity hash over the complete authoritative report payload.

Evidence is included when its analytical window overlaps the report period.
The report records this limitation and does not claim exclusive attribution to
that shift or day.

## Persistence

- `_mip_reports`: complete reconstructable report snapshots.
- `_mip_report_runs`: report-generation execution history.

Reports are deduplicated by type and time window. `--force` rebuilds the same
report after logic or source-memory changes.

## Commands

```powershell
.\.venv\Scripts\mip.exe report generate --type shift
.\.venv\Scripts\mip.exe report generate --type day
.\.venv\Scripts\mip.exe report generate --type period
.\.venv\Scripts\mip.exe report generate --type period --start 2026-05-01 --end 2026-06-01
.\.venv\Scripts\mip.exe report list --json
.\.venv\Scripts\mip.exe report show <report-id>
.\.venv\Scripts\mip.exe report verify <report-id>
```

`mip report verify` recalculates the integrity hash, verifies source finding
and investigation references, and confirms that prompt and tool contracts are
stored. Any change to authoritative report content invalidates verification.
