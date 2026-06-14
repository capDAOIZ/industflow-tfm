$ErrorActionPreference = "Stop"
$script:Root = Split-Path -Parent $PSScriptRoot
$script:SourceUri = "mongodb://localhost:27017/mip"
$script:DemoUri = "mongodb://localhost:27017/mip_demo"
$script:DemoDatabase = "mip_demo"

function Write-Step([string]$Message) {
    Write-Host "`n==> $Message" -ForegroundColor Cyan
}

function Assert-Command([string]$Name, [string]$InstallHint) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command '$Name' was not found. $InstallHint"
    }
}

function Invoke-Native([string]$Description, [scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Description failed with exit code $LASTEXITCODE."
    }
}

function Invoke-Mip {
    & "$script:Root\.venv\Scripts\python.exe" -m industflow_starter.cli @args
}

function Wait-Until(
    [string]$Description,
    [scriptblock]$Probe,
    [int]$TimeoutSeconds = 120,
    [int]$IntervalSeconds = 2
) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        try {
            if (& $Probe) { return }
        } catch {
            # Transient startup errors are expected until the deadline.
        }
        Start-Sleep -Seconds $IntervalSeconds
    } while ((Get-Date) -lt $deadline)
    throw "Timed out after $TimeoutSeconds seconds waiting for $Description."
}

function Assert-Prerequisites([string]$PythonCommand = "python") {
    Assert-Command $PythonCommand "Install Python 3.11 or newer and add it to PATH."
    Assert-Command "docker" "Install and start Docker Desktop."
    $versionText = (& $PythonCommand -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')").Trim()
    if ($LASTEXITCODE -ne 0 -or [version]$versionText -lt [version]"3.11") {
        throw "Python 3.11 or newer is required. Detected: $versionText"
    }
}

function Start-DockerAndWait {
    $ready = $false
    try {
        docker info --format "{{.ServerVersion}}" 2>$null | Out-Null
        $ready = $LASTEXITCODE -eq 0
    } catch {}
    if (-not $ready) {
        $desktop = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
        if (-not (Test-Path $desktop)) {
            throw "Docker engine is unavailable and Docker Desktop could not be found at '$desktop'."
        }
        Write-Step "Starting Docker Desktop"
        Start-Process -FilePath $desktop -WindowStyle Hidden
        Wait-Until "Docker engine" {
            docker info --format "{{.ServerVersion}}" 2>$null | Out-Null
            return $LASTEXITCODE -eq 0
        } 240 4
    }
}

function Start-MongoAndWait {
    Write-Step "Starting MongoDB"
    Invoke-Native "Docker Compose configuration validation" { docker compose config --quiet }
    $dockerProcess = Start-Process -FilePath (Get-Command docker).Source `
        -ArgumentList @("compose", "up", "-d", "mongodb") `
        -NoNewWindow -Wait -PassThru
    if ($dockerProcess.ExitCode -ne 0) {
        throw "MongoDB startup failed with exit code $($dockerProcess.ExitCode)."
    }
    Wait-Until "MongoDB health" {
        docker compose exec -T mongodb mongosh --quiet --eval "quit(db.adminCommand('ping').ok ? 0 : 1)" 2>$null
        return $LASTEXITCODE -eq 0
    } 180 3
}

function Test-OllamaApi {
    try {
        return (Invoke-WebRequest -UseBasicParsing "http://localhost:11434/api/tags" -TimeoutSec 3).StatusCode -eq 200
    } catch {
        return $false
    }
}

function Test-OllamaModel([string]$Model) {
    try {
        $response = Invoke-RestMethod "http://localhost:11434/api/tags" -TimeoutSec 3
        $names = @($response.models | ForEach-Object { $_.name })
        return $names -contains $Model -or $names -contains "${Model}:latest"
    } catch {
        return $false
    }
}

function Start-OllamaAndWait([string]$OllamaCommand = "ollama") {
    Write-Step "Checking Ollama"
    $healthy = Test-OllamaApi
    if (-not $healthy) {
        $command = Get-Command $OllamaCommand -ErrorAction SilentlyContinue
        if (-not $command) {
            throw "Ollama executable was not found."
        }
        Start-Process -FilePath $command.Source -ArgumentList "serve" -WindowStyle Hidden
    }
    Wait-Until "Ollama API" {
        Test-OllamaApi
    } 90 2
}

function Assert-Venv {
    if (-not (Test-Path "$script:Root\.venv\Scripts\python.exe")) {
        throw "Virtual environment is missing. Run .\scripts\setup.ps1 first."
    }
}

function Set-DemoEnvironment {
    $env:MONGO_URI = $script:DemoUri
    $env:MIP_SOURCE_MONGO_URI = $script:SourceUri
}

function Prepare-Demo {
    Assert-Venv
    Set-DemoEnvironment
    Write-Step "Preparing idempotent demo state"
    Invoke-Native "Demo preparation" {
        Invoke-Mip --uri $script:SourceUri demo prepare --database $script:DemoDatabase --quiet
    }
}

function Assert-SourceHealthy {
    Assert-Venv
    Write-Step "Checking protected historical source"
    Invoke-Native "Historical source health check" {
        Invoke-Mip --uri $script:SourceUri health
    }
}
