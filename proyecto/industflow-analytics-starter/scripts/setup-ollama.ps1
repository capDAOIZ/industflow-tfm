param(
    [ValidateSet("Ask", "Install", "Skip")]
    [string]$Mode = "Ask",
    [switch]$SkipModelPull
)

. "$PSScriptRoot\common.ps1"

$requiredModels = @("qwen2.5:3b", "qwen2.5:1.5b", "nomic-embed-text")

function Confirm-OllamaAction([string]$Message) {
    $answer = Read-Host "$Message [S/N]"
    if ([string]::IsNullOrWhiteSpace($answer)) { return $false }
    return $answer.Trim() -match "^(s|si|y|yes)$"
}

function Get-OllamaExecutable {
    $command = Get-Command "ollama" -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }

    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"),
        (Join-Path $env:ProgramFiles "Ollama\ollama.exe")
    )
    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) {
            $directory = Split-Path -Parent $candidate
            if (($env:PATH -split ";") -notcontains $directory) {
                $env:PATH = "$directory;$env:PATH"
            }
            return $candidate
        }
    }
    return $null
}

function Install-OllamaWithWinget {
    $winget = Get-Command "winget" -ErrorAction SilentlyContinue
    if (-not $winget) {
        Write-Warning "winget is unavailable. Install Ollama manually from https://ollama.com/download/windows"
        return $false
    }
    Write-Step "Installing Ollama with winget"
    & $winget.Source install --id Ollama.Ollama --exact `
        --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Automatic Ollama installation failed with exit code $LASTEXITCODE."
        return $false
    }
    return [bool](Get-OllamaExecutable)
}

function Get-MissingOllamaModels([string]$Ollama) {
    $installed = @()
    try {
        $installed = @(& $Ollama list 2>$null | Select-Object -Skip 1 | ForEach-Object {
            ($_ -split "\s+")[0]
        })
    } catch {
        return $requiredModels
    }
    return @($requiredModels | Where-Object {
        $installed -notcontains $_ -and $installed -notcontains "${_}:latest"
    })
}

if ($Mode -eq "Skip") {
    Write-Host "Ollama setup skipped. Deterministic and lexical fallbacks remain available."
    return
}

$ollama = Get-OllamaExecutable
if (-not $ollama) {
    $install = $Mode -eq "Install"
    if ($Mode -eq "Ask") {
        $install = Confirm-OllamaAction "Ollama no esta instalado. Desea instalarlo automaticamente con winget?"
    }
    if (-not $install -or -not (Install-OllamaWithWinget)) {
        Write-Warning "Continuing without Ollama. Conversational AI will use controlled fallbacks."
        return
    }
    $ollama = Get-OllamaExecutable
}

try {
    Start-OllamaAndWait -OllamaCommand $ollama
} catch {
    Write-Warning "Ollama could not be started: $($_.Exception.Message)"
    Write-Warning "Continuing with controlled fallbacks."
    return
}

if ($SkipModelPull) {
    Write-Host "Ollama is ready; model downloads were skipped."
    return
}

$missing = @(Get-MissingOllamaModels $ollama)
if (-not $missing.Count) {
    Write-Host "Ollama and all required local models are ready." -ForegroundColor Green
    return
}

$download = $Mode -eq "Install"
if ($Mode -eq "Ask") {
    Write-Host "Missing local models: $($missing -join ', ')"
    $download = Confirm-OllamaAction "Desea descargar los modelos de IA local que faltan?"
}
if (-not $download) {
    Write-Warning "Missing models were not downloaded. Available fallbacks will be used."
    return
}

foreach ($model in $missing) {
    Invoke-Native "Ollama model pull ($model)" { & $ollama pull $model }
}
Write-Host "Ollama and all required local models are ready." -ForegroundColor Green
