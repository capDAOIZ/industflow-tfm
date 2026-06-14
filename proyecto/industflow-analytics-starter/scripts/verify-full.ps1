. "$PSScriptRoot\common.ps1"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
Assert-Prerequisites
Start-DockerAndWait
Start-MongoAndWait
try {
    Start-OllamaAndWait
} catch {
    Write-Warning "Ollama is unavailable; full verification will test controlled fallbacks."
}
Assert-SourceHealthy
Prepare-Demo
Write-Step "Running complete test suite"
Invoke-Native "Complete test suite" { & .\.venv\Scripts\python.exe -m pytest -q }
Write-Step "Running integrated audit"
Invoke-Native "Integrated audit" { Invoke-Mip --uri $script:DemoUri audit }
Write-Step "Running complete technical evaluation"
Invoke-Native "Complete technical evaluation" { Invoke-Mip --uri $script:DemoUri evaluate full }
Write-Host "`nFull verification: PASS" -ForegroundColor Green
