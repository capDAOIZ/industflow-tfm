param(
    [switch]$ImportSource,
    [string]$DataPath = ".\data",
    [string]$Python = "python",
    [ValidateSet("Ask", "Install", "Skip")]
    [string]$OllamaMode = "Ask",
    [switch]$SkipModelPull,
    [switch]$ForceDependencyInstall
)
. "$PSScriptRoot\common.ps1"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Assert-Prerequisites $Python
Start-DockerAndWait
Write-Step "Preparing Python environment"
$createdVenv = $false
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    & $Python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed." }
    $createdVenv = $true
}
$environmentReady = $false
if (-not $createdVenv -and -not $ForceDependencyInstall) {
    $previousLocation = Get-Location
    try {
        Set-Location $env:TEMP
        & "$root\.venv\Scripts\python.exe" -c "import fastapi, langchain, langchain_ollama, pymongo, pytest, uvicorn, industflow_starter"
        $environmentReady = $LASTEXITCODE -eq 0
    } finally {
        Set-Location $previousLocation
    }
}
if ($environmentReady) {
    Write-Host "Existing virtual environment is complete; dependency installation skipped."
} else {
    Invoke-Native "Dependency installation" { & .\.venv\Scripts\python.exe -m pip install -e ".[dev]" }
}
Invoke-Native "Python dependency consistency check" { & .\.venv\Scripts\python.exe -m pip check }
Start-MongoAndWait
& "$PSScriptRoot\setup-ollama.ps1" -Mode $OllamaMode -SkipModelPull:$SkipModelPull

if ($ImportSource) {
    if (-not (Test-Path $DataPath)) {
        throw "Historical data path does not exist: $DataPath"
    }
    Write-Step "Importing protected historical source with explicit confirmation"
    Invoke-Native "Historical source import" {
        Invoke-Mip --uri $script:SourceUri import --confirm-source-write --data $DataPath
    }
}

Assert-SourceHealthy
Prepare-Demo
Write-Step "Preparing semantic catalog"
if ((Test-OllamaApi) -and (Test-OllamaModel "nomic-embed-text")) {
    Invoke-Native "Semantic catalog preparation" { Invoke-Mip --uri $script:DemoUri semantic prepare }
} else {
    Write-Warning "Preparing lexical semantic catalog without Ollama embeddings."
    Invoke-Native "Lexical semantic catalog preparation" {
        Invoke-Mip --uri $script:DemoUri semantic prepare --no-embeddings
    }
}
Write-Host "`nSetup complete. Writable demo database: mip_demo" -ForegroundColor Green
