# Integrated audit: Roadmap Steps 1-3

This document records the general functional review completed before starting
the continuous observer.

## Repeatable audit command

```powershell
.\.venv\Scripts\mip.exe audit
.\.venv\Scripts\mip.exe audit --json
```

The integrated audit verifies:

- Step 1 health contract: MongoDB version, collections, exact counts, indexes.
- Step 2 quality contract: no structural data errors.
- Step 3 registry: every analytics tool executes and returns read-only evidence.
- Invalid result limits are rejected.
- Unknown tool parameters are rejected.

## Individual verification

### Step 1: foundation

- A clean isolated database was imported from the original JSONL files.
- All `504,947` documents were loaded.
- All required indexes were created.
- Health passed all `14/14` checks.
- Import preflight now rejects missing files before dropping collections.
- Invalid batch sizes are rejected.

### Step 2: domain and quality

- The semantic catalog is machine-readable.
- The current bundle passes structural quality checks.
- Known limitations remain visible as warnings.
- All seven canonical example queries execute successfully.
- JSON output from catalog and quality commands is valid.

### Step 3: analytics engine

- All five registered tools execute against the real bundle.
- Dates, dimensions, identifiers, result limits, and sample sizes are checked.
- Unknown tools and parameters are rejected.
- `$out` and `$merge` stages are rejected, including nested pipelines.
- Aggregations have a 30-second server-side timeout.
- Results are bounded and include evidence and warnings.
- Loss ranking reconciles exactly with the canonical scrap count:
  `704 ranked losses = 704 completed NOK products`, and loss shares sum to `1`.

## Collective verification

A clean database named `mip_audit` was created from the original bundle. The
following sequence passed end to end:

```text
JSONL import
  -> indexes
  -> health contract
  -> quality contract
  -> every analytics tool
  -> negative contract checks
```

The isolated audit database was removed after verification.

## Defects found and corrected during review

- Missing JSONL files could previously result in a partial reload. Import now
  validates the complete delivery before dropping any collection.
- Step 3 temporal filters lacked dedicated indexes. Indexes were added for
  `products.steps.createdAt` and `workshifts.startedAt`.
- Analytics tools accepted unknown parameters silently. They now reject them.
- Analytics aggregation execution lacked a server-side timeout. A configurable
  timeout is now enforced. The default was raised from an initially tested
  30 seconds to 120 seconds after concurrent audit execution proved that the
  lower value could cancel valid rework analysis.
- Shift fulfillment did not protect against zero expected output. It now
  handles it safely and excludes non-positive targets.
- Shift-performance downtime did not apply every canonical downtime validity
  rule. It now excludes cancelled, non-positive, and over-shift entries.
- The frozen expected-count contract could omit collections. It must now match
  the complete required collection set.
- Operational CLI errors could produce raw tracebacks. Expected filesystem,
  configuration, and MongoDB errors now return clean non-zero CLI failures.

## Verification results

- Automated tests: `30 passed`.
- Canonical examples: `7/7 passed`.
- Registered analytics tools: `5/5 passed`.
- Health checks: `14/14 passed`.
- Integrated audit: `PASS`.
- Clean isolated rebuild and audit: `PASS`.

## Residual risks before later roadmap stages

- `readOnly=true` currently means the registered analytics path validates and
  executes only read-only aggregation pipelines. The local MongoDB server does
  not yet enforce a separate read-only database credential. This must be added
  before exposing an agent or external API to untrusted input.
- Exact frozen counts are correct for the current static bundle. Continuous
  ingestion will require a different health contract in Roadmap Step 9.
- Statistical anomaly signals identify unusual distributions, not causes.
- The current test suite uses the live local MongoDB instance for integration
  tests; CI isolation is not yet configured.

## Conclusion

Steps 1-3 function correctly individually and as a single foundation. The
system is ready to begin Step 4, provided the observer continues to use only the
registered analytics engine and does not bypass its contracts.
