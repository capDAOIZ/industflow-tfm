# Step 1: reproducible project base

This guide is the completion contract for Roadmap Step 1. It starts MongoDB,
installs the package, imports the supplied static bundle, and verifies that the
database matches the frozen expected state.

## Requirements

- Docker Desktop with Docker Compose.
- Python 3.11 or newer, or `uv`.
- The supplied bundle available outside this repository.

## Configuration

The application reads these environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `MONGO_URI` | `mongodb://localhost:27017/mip` | MongoDB connection and database |
| `MIP_DATA_DIR` | `data` | Directory containing `platform_*.jsonl` |
| `MIP_EXPECTED_COUNTS` | `config/expected_counts.json` | Frozen bundle counts |
| `MIP_MONGO_TIMEOUT_MS` | `5000` | Connection timeout |
| `MIP_QUERY_TIMEOUT_MS` | `120000` | Analytics server-side query timeout |

`.env.example` documents the configuration used for the supplied workspace.
The application does not automatically load `.env` files; export the variables
through the shell or pass CLI arguments.

## Reproducible setup with PowerShell

```powershell
docker compose up -d

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

.\.venv\Scripts\mip.exe import --data ..\bundle\data
.\.venv\Scripts\mip.exe health
.\.venv\Scripts\mip.exe summary

.\.venv\Scripts\python.exe -m pytest
```

## Reproducible setup with uv

```bash
docker compose up -d
uv sync --extra dev
uv run mip import --data ../bundle/data
uv run mip health
uv run mip summary
uv run pytest
```

## Health contract

`mip health` exits with code `0` only when:

- MongoDB responds and its major version is at least 7.
- All seven required collections exist.
- Every collection matches the frozen document count.
- All indexes required by the starter exist.

For automation:

```powershell
.\.venv\Scripts\mip.exe health --json
```

When a different bundle is intentionally accepted, review it first and then
update `config/expected_counts.json`. Do not silently update frozen counts
during import because that would hide incomplete deliveries.

## Known observations in the supplied bundle

- Some workshift documents represent scheduled or not-yet-executed shifts and
  contain zero production. Step 2 must define when a shift is analytically
  comparable.
- Step names contain non-ASCII characters. The `mip` CLI emits UTF-8; standalone
  example scripts may still require `$env:PYTHONIOENCODING = "utf-8"` on legacy
  Windows terminals.
- Very large cycle-time values exist. Step 2 must define validity rules before
  they are treated as production anomalies.
- The bundle is static and begins on May 1, 2026. Continuous ingestion belongs
  to Roadmap Step 9.
