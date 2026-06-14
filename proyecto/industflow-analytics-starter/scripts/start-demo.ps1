param([int]$Port = 8010)
. "$PSScriptRoot\common.ps1"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
Set-DemoEnvironment

$listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1
if ($listener) {
    try {
        $health = Invoke-RestMethod "http://127.0.0.1:$Port/api/health" -TimeoutSec 5
        if ($health.status -eq "ok" -and $health.database -eq $script:DemoDatabase) {
            Write-Host "Industflow is already running at http://127.0.0.1:$Port/" -ForegroundColor Green
            return
        }
    } catch {
        # A non-Industflow listener is handled by the explicit error below.
    }
    $owner = Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
    throw "Port $Port is occupied by PID $($listener.OwningProcess) ($($owner.ProcessName))."
}

Assert-Prerequisites
Start-DockerAndWait
Start-MongoAndWait
try {
    Start-OllamaAndWait
} catch {
    Write-Warning "Ollama is unavailable; the application will use controlled fallbacks."
}
Assert-SourceHealthy
Prepare-Demo
if ((Test-OllamaApi) -and (Test-OllamaModel "nomic-embed-text")) {
    Invoke-Native "Semantic catalog preparation" { Invoke-Mip --uri $script:DemoUri semantic prepare }
} else {
    Write-Warning "Preparing lexical semantic catalog without Ollama embeddings."
    Invoke-Native "Lexical semantic catalog preparation" {
        Invoke-Mip --uri $script:DemoUri semantic prepare --no-embeddings
    }
}
Write-Host "`nOpening Industflow at http://127.0.0.1:$Port/" -ForegroundColor Green
Invoke-Native "Application server" { Invoke-Mip --uri $script:DemoUri serve --host 127.0.0.1 --port $Port }
