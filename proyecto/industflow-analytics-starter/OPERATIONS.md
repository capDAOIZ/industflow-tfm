# Operations

## Database policy

- `mip`: protected historical source. Analytical reads are allowed.
- `mip_demo*`: writable simulation and operational memory.
- `mip import --confirm-source-write`: the only explicit source-write path.
- Demo initialization always reads from `mip` and writes to `mip_demo`.

## Automated bootstrap

```powershell
.\scripts\bootstrap.ps1 -ImportSource -DataPath ..\bundle\data
```

The bootstrap is the supported clean-machine entry point. It executes:

1. Prerequisite and version checks.
2. Docker Desktop startup when its engine is installed but stopped.
3. Python virtual environment, dependency installation and `pip check`.
4. MongoDB startup with an active health probe.
5. Ollama startup and required model preparation.
6. Explicit historical import only when `-ImportSource` is supplied.
7. Historical source health verification.
8. Idempotent minimum demo preparation.
9. Semantic catalog preparation.
10. Fast or full verification.
11. Web server startup.

Every native command is checked for a non-zero exit code. The process stops at
the first failed stage with a specific error instead of continuing with a
partially prepared environment.

Ollama is handled separately because the application has controlled fallbacks.
The default `-OllamaMode Ask` requests confirmation before installing Ollama
through `winget` and before downloading missing models. `-OllamaMode Install`
performs those steps non-interactively, while `-OllamaMode Skip` leaves the
machine unchanged and continues with reduced conversational capabilities.
Models already present are never downloaded again.

The virtual environment is reused after its required imports are validated.
`-ForceDependencyInstall` performs an explicit reinstall and should only be
used while the web server is stopped because Windows locks active executables.

`mip demo prepare` never resets an initialized demo. It only initializes when
missing, creates one minimum normal simulation when no simulation exists, and
creates one deterministic investigation when no investigation exists.

Docker Compose uses the explicit project name `industflow-analytics-starter`.
Only one project instance should be run on ports `27017` and `8010` at a time.

## Frozen academic delivery

Run the expensive full verification once and freeze its outputs:

```powershell
.\scripts\capture-final-evidence.ps1
.\scripts\prepare-delivery.ps1
```

`prepare-delivery.ps1` never reruns the suite. It requires the frozen evidence,
copies only approved project files and the seven historical JSONL files,
generates a manifest and SHA-256 checksums, creates the complete ZIP and
validates both folder and archive.

## Recovery

```powershell
.\.venv\Scripts\mip.exe --uri mongodb://localhost:27017/mip_demo chat recover --stale-after 60
.\.venv\Scripts\mip.exe --uri mongodb://localhost:27017/mip_demo semantic status
```

Chat runs exceeding the configured attempt limit finish as `failed`; completed messages and
tool calls are not recreated.

## Continuous connection

The demonstration uses reproducible synthetic incremental events. It does not connect to a
real industrial production feed. Replacing that source would retain the same incremental
contract, analytics, observer, chat, and evidence layers.
