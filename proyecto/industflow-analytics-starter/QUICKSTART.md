# Quickstart

## Windows: one-command installation

The recommended command checks prerequisites, creates the virtual environment,
starts MongoDB and Ollama, imports the protected historical source, prepares an
idempotent demo, runs the complete verification and starts the web application:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\bootstrap.ps1 -ImportSource -DataPath ..\bundle\data
```

Open `http://127.0.0.1:8010/`.

The command is safe to run again without `-ImportSource`. It preserves the
existing `mip_demo`, creates only missing minimum demo state, and never writes
to `mip` unless `-ImportSource` is explicitly supplied.

```powershell
.\scripts\bootstrap.ps1
```

Prepare and verify without starting the web server:

```powershell
.\scripts\bootstrap.ps1 -StartServer:$false
```

Use the quicker verification during development:

```powershell
.\scripts\bootstrap.ps1 -Verification fast -StartServer:$false
```

The first installation takes longer because it imports the historical sample,
downloads local models and creates semantic embeddings.

Ollama is optional but recommended for the complete conversational experience.
The default `Ask` mode detects it and asks before installing Ollama with
`winget` or downloading any missing models. Existing installations and models
are never downloaded again.

```powershell
.\scripts\bootstrap.ps1 -OllamaMode Ask
.\scripts\bootstrap.ps1 -OllamaMode Install
.\scripts\bootstrap.ps1 -OllamaMode Skip
```

`Install` is suitable for unattended setup. `Skip` continues with the
deterministic and lexical fallbacks. Neither mode changes Docker, Python or
MongoDB installation.

An existing complete virtual environment is reused so the bootstrap can safely
run while the web application is already active. To reinstall dependencies,
stop the web server first and run:

```powershell
.\scripts\bootstrap.ps1 -ForceDependencyInstall
```

## Staged commands

The individual stages remain available for diagnosis:

```powershell
.\scripts\setup.ps1 -ImportSource -DataPath ..\bundle\data
.\scripts\verify-fast.ps1
.\scripts\verify-full.ps1
.\scripts\start-demo.ps1 -Port 8010
```

`setup.ps1` calls the idempotent `mip demo prepare` command. This guarantees a
minimum incremental cycle, observer findings and one deterministic
investigation so that a clean installation is immediately demonstrable and
auditable.

All simulated and operational writes use `mip_demo*`.

Do not run `pytest` directly without setting `MONGO_URI`; the default CLI
database is the protected historical source. The verification scripts always
set the correct writable demo database.

## Self-contained delivery layout

Inside the final academic delivery, start from its root and use:

```powershell
cd proyecto\industflow-analytics-starter
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\bootstrap.ps1 -ImportSource -DataPath ..\..\bundle\data
```

The packaged data path is verified automatically before the delivery ZIP is
created.
