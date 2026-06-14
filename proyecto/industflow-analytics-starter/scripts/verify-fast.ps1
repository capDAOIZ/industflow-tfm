. "$PSScriptRoot\common.ps1"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
Assert-Prerequisites
Start-DockerAndWait
Start-MongoAndWait
Assert-SourceHealthy
Prepare-Demo
Write-Step "Compiling Python sources"
Invoke-Native "Python compilation" { & .\.venv\Scripts\python.exe -m compileall -q industflow_starter }
Write-Step "Running fast test suite"
Invoke-Native "Fast test suite" { & .\.venv\Scripts\python.exe -m pytest -q -m "not integration" }
Write-Step "Running integrated audit"
Invoke-Native "Integrated audit" { Invoke-Mip --uri $script:DemoUri audit }
Write-Host "`nFast verification: PASS" -ForegroundColor Green
