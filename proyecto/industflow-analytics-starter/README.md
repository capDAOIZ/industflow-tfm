# Industflow Production Intelligence

A local, auditable production-intelligence demonstrator built from an
**Industflow** historical data slice. It combines approved read-only analytics,
incremental synthetic production, incidents, investigations, action plans and a
safe conversational interface powered by local Ollama models.

The CLI command is `mip` (short for *manufacturing-intelligence package*).

## About Industflow

**Industflow** is a manufacturing-intelligence platform built by
**Industware s.r.o.** It connects the production floor — lines, stations,
operators, tools — and captures what's actually happening, piece by piece:

- **Production tracking.** Each product gets a serial number and is followed
  through every stage of its build (forming → assembly → testing → packing).
  Multiple stations can contribute to one product across one or more groups.
- **Step-level execution.** Steps are configured per product type by
  quality and process operators. Each step instance records timing, the
  station that ran it, OK/NOK status, captured measurements (electrical
  resistance, leak/tightness, thickness, vision checks), and a full retry
  history.
- **Shift management.** Three shifts per day per line, with automatic
  expected-vs-actual output reconciliation and downtime classification
  (planned vs unplanned, machine pause vs operator break, coded reasons).
- **Quality & traceability.** Defects are coded against a controlled
  codebook; products can be flagged as suspect for follow-up; first-piece
  and tester samples get extra checkpoints. A defect-history audit log
  preserves changes over time.

This repository is the receiver-side companion to a redacted data export
shared by an Industflow customer.

The historical `mip` database is protected from application writes. All
simulation and operational memory use writable `mip_demo*` databases.

## Prerequisites

- **Windows 10/11** with PowerShell.
- **Python 3.11 or newer**.
- **Docker Desktop**, used to run MongoDB 7.
- **Ollama** (optional but recommended), used locally for planning,
  explanations and semantic embeddings. The bootstrap can install it after
  explicit confirmation; controlled fallbacks remain available without it.
- The supplied historical data imported into the protected `mip` database.

## Quickstart

Recommended one-command installation, verification and startup:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\bootstrap.ps1 -ImportSource -DataPath ..\bundle\data
```

Open `http://127.0.0.1:8010/`.

The import flag is required on a clean computer because the large historical
data files are deliberately excluded from Git. After the first setup, use the
normal non-importing command:

```powershell
.\scripts\bootstrap.ps1
```

The bootstrap is idempotent and stops on the first failed prerequisite,
installation, health, verification or startup stage. See
[`QUICKSTART.md`](QUICKSTART.md) for staged commands and diagnostic options.

## Final delivery

The self-contained academic delivery is generated only after freezing the final
technical evidence:

```powershell
.\scripts\capture-final-evidence.ps1
.\scripts\prepare-delivery.ps1
```

The resulting folder and ZIP include the source code, historical JSONL files,
TFM memory, final verification evidence, manifest and SHA-256 hashes. The
package validates itself with `scripts\verify-delivery.ps1`.

## Verification

```powershell
.\scripts\verify-fast.ps1
.\scripts\verify-full.ps1
```

The full verification runs the complete test suite and formal technical
evaluation and can take considerably longer.

The complete reproducible setup, environment variables, tests, and health
contract are documented in [`docs/STEP_1_BASE.md`](docs/STEP_1_BASE.md).

The executable domain model, KPI eligibility rules, and quality contract are
documented in [`docs/STEP_2_DOMAIN_QUALITY.md`](docs/STEP_2_DOMAIN_QUALITY.md).

```bash
uv run mip catalog   # entity and KPI semantic contract
uv run mip quality   # current data-quality profile and limitations
uv run mip tools     # available read-only analytics tools
uv run mip audit     # verify the implemented flow
uv run mip observe run
uv run mip observe findings
uv run mip investigate next --no-llm
uv run mip investigate list
uv run mip report generate --type period
uv run mip report list
uv run mip ask "¿Cuáles son los principales fallos?"
uv run mip evaluate run
uv run mip stream status
uv run mip stream ingest events.jsonl
uv run mip demo init
uv run mip demo run --scenario mixed --cycles 1 --products 50
uv run mip serve
```

The extensible analytics engine and tool contract are documented in
[`docs/STEP_3_ANALYTICS_ENGINE.md`](docs/STEP_3_ANALYTICS_ENGINE.md).

The complete pre-observer review is recorded in
[`docs/AUDIT_STEPS_1_3.md`](docs/AUDIT_STEPS_1_3.md).

The persistent observation cycle, checkpoints, and finding contract are
documented in [`docs/STEP_4_OBSERVER.md`](docs/STEP_4_OBSERVER.md).

The controlled finding investigator and optional local Ollama narrative are
documented in [`docs/STEP_5_INVESTIGATOR.md`](docs/STEP_5_INVESTIGATOR.md).

Auditable memory, recommendations, and automatic operational reports are
documented in [`docs/STEP_6_REPORTS.md`](docs/STEP_6_REPORTS.md).

The controlled natural-language API and initial operations interface are
documented in [`docs/STEP_7_API_UI.md`](docs/STEP_7_API_UI.md).

The repeatable correctness, security, and reliability evaluation is documented
in [`docs/STEP_8_EVALUATION.md`](docs/STEP_8_EVALUATION.md).

The idempotent incremental ingestion contract, checkpoints, retries, and
production-source boundary are documented in
[`docs/STEP_9_INCREMENTAL_OPERATION.md`](docs/STEP_9_INCREMENTAL_OPERATION.md).

The isolated, historically profiled live-production simulator is documented in
[`docs/SIMULATED_LIVE_DEMO.md`](docs/SIMULATED_LIVE_DEMO.md).

That's it. From here, run any of the example scripts.

## Example queries

Every script in `examples/` is independently runnable and prints a table.

```bash
uv run examples/01_outcomes.py            # scrap vs good vs in-flight
uv run examples/02_daily_scrap_rate.py    # day-by-day NOK %
uv run examples/03_loss_by_defect.py      # top defect codes
uv run examples/04_shift_comparison.py    # recent shifts
uv run examples/05_first_pass_yield.py    # FPY per step
uv run examples/06_step_cycle_time.py     # mean / p50 step duration
uv run examples/07_downtime_by_reason.py  # downtime minutes by reason
```

The example scripts are also self-contained — each one carries its own
PEP 723 dependency block, so this works too:

```bash
./examples/01_outcomes.py
```

## Customizing

`industflow_starter/queries.py` holds every aggregation. Each function takes a `db`
handle and returns a list of dicts. Easy to copy into a Jupyter notebook,
feed into pandas, or repurpose for a Grafana / Metabase dashboard.

```python
from industflow_starter.db import get_db
from industflow_starter.queries import daily_scrap_rate

rows = daily_scrap_rate(get_db())
# do whatever: pandas, plotly, csv...
```

## Re-importing

Importing replaces source collections and is intentionally protected. Use
`.\scripts\setup.ps1 -ImportSource -DataPath C:\path\to\data` only when a fresh
historical data drop must be loaded.

## What's in the data

Four docs, depending on what you're after — the first two are in this repo,
the second two ship with the data drop:

- **[ABOUT_DATA.md](ABOUT_DATA.md)** — cookbook-style: model, collections,
  9 "try this" snippets, joining patterns, gotchas. Start here.
- **[AI_IDEAS.md](AI_IDEAS.md)** — eight concrete projects you can build
  with this data + an LLM (shift narrator, anomaly flagging, defect
  clustering, NL Q&A over operations, trend summarizer…), each with what
  feeds it, an implementation sketch, and honest caveats.
- **`SCHEMA.md`** (in the data drop) — every collection's fields with type,
  presence frequency, and a description where one was extractable. Open
  this when you want to know what a particular field means.
- **`RECEIVER.md`** (in the data drop) — full domain orientation, joining
  patterns, indexes, caveats list. The sender's reference document.

Both `SCHEMA.md` and `schema.json` are rendered from the same source —
`schema.json` is the machine-readable version (use it from code), `SCHEMA.md`
is the same content laid out for humans.

## Troubleshooting

- **`MONGO_URI must include a database name`** — your URI is missing `/dbname`
  at the end. Default uses `mip` after the host.
- **`bson.errors.InvalidBSON: ...`** — the JSONL files were probably modified
  in a way that broke Extended JSON. Re-fetch from the sender.
- **`$median` not recognized** — needs MongoDB 7.0+. Drop the `p50Sec` line
  in `industflow_starter/queries.py::step_cycle_time` if you're on older Mongo.
Run the complete TFM evidence suite, including the conversational benchmark and
Incident Intelligence evaluation:

```powershell
.\.venv\Scripts\mip.exe --uri mongodb://localhost:27017/mip_demo evaluate full
```

The overall score remains pending until real usability-study feedback is added.
