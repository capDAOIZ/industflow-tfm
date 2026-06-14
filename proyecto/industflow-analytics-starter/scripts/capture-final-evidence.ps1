param(
    [string]$OutputDirectory = "delivery-evidence",
    [switch]$SkipVerification
)

. "$PSScriptRoot\common.ps1"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$target = [IO.Path]::GetFullPath((Join-Path $root $OutputDirectory))

if (-not $target.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Evidence output must stay inside the project root."
}

New-Item -ItemType Directory -Path $target -Force | Out-Null
$verificationLog = Join-Path $target "verificacion_completa.txt"
$healthJson = Join-Path $target "salud_fuente.json"
$auditJson = Join-Path $target "auditoria.json"
$evaluationJson = Join-Path $target "evaluacion_tecnica.json"
$apiHealthJson = Join-Path $target "salud_aplicacion.json"
$rawVerificationLog = Join-Path $env:TEMP "industflow-final-verification-$PID.txt"

if (-not $SkipVerification) {
    Write-Step "Running and capturing the single final full verification"
    & "$PSScriptRoot\verify-full.ps1" *>&1 | Tee-Object -FilePath $rawVerificationLog
    if ($LASTEXITCODE -ne 0) { throw "Final full verification failed." }
    $verificationText = Get-Content -LiteralPath $rawVerificationLog -Raw
    $verificationText = $verificationText.Replace($root, "<PROJECT_ROOT>")
    $verificationText = $verificationText.Replace($env:USERPROFILE, "<USER_HOME>")
    $verificationText | Set-Content -LiteralPath $verificationLog -Encoding utf8
    Remove-Item -LiteralPath $rawVerificationLog -Force
} elseif (-not (Test-Path $verificationLog)) {
    throw "Cannot skip verification because the frozen verification log does not exist."
}

Write-Step "Capturing machine-readable final evidence"
$health = Invoke-Mip --uri $script:SourceUri health --json
if ($LASTEXITCODE -ne 0) { throw "Source health evidence failed." }
$health | Set-Content -LiteralPath $healthJson -Encoding utf8

$audit = Invoke-Mip --uri $script:DemoUri audit --json
if ($LASTEXITCODE -ne 0) { throw "Audit evidence failed." }
$audit | Set-Content -LiteralPath $auditJson -Encoding utf8

$evaluationCode = @'
from bson.json_util import dumps
from industflow_starter.db import get_db
from industflow_starter.full_evaluation import FULL_EVALUATIONS_COLLECTION
db = get_db("mongodb://localhost:27017/mip_demo")
document = db[FULL_EVALUATIONS_COLLECTION].find_one({}, sort=[("createdAt", -1)])
if document is None:
    raise SystemExit("No full evaluation is available")
print(dumps(document, indent=2))
'@
$evaluationScript = Join-Path $env:TEMP "industflow-export-evaluation-$PID.py"
try {
    $evaluationCode | Set-Content -LiteralPath $evaluationScript -Encoding utf8
    $evaluation = & .\.venv\Scripts\python.exe $evaluationScript
    if ($LASTEXITCODE -ne 0) { throw "Technical evaluation evidence failed." }
    $evaluation | Set-Content -LiteralPath $evaluationJson -Encoding utf8
} finally {
    Remove-Item -LiteralPath $evaluationScript -Force -ErrorAction SilentlyContinue
}

try {
    $apiHealth = Invoke-RestMethod "http://127.0.0.1:8010/api/health" -TimeoutSec 10
    $apiHealth | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath $apiHealthJson -Encoding utf8
} catch {
    @{
        status = "not_running"
        note = "The final verification passed; the optional web server was not active during evidence capture."
    } | ConvertTo-Json | Set-Content -LiteralPath $apiHealthJson -Encoding utf8
}

$requiredSignals = @{
    verification = Select-String -LiteralPath $verificationLog -Pattern "156 passed" -Quiet
    health = (Get-Content -LiteralPath $healthJson -Raw | ConvertFrom-Json).ok -eq $true
    audit = (Get-Content -LiteralPath $auditJson -Raw | ConvertFrom-Json).ok -eq $true
    evaluation = (Get-Content -LiteralPath $evaluationJson -Raw | ConvertFrom-Json).score.technical -eq 100
}
if ($requiredSignals.Values -contains $false) {
    throw "Captured evidence does not satisfy the frozen acceptance criteria: $($requiredSignals | ConvertTo-Json -Compress)"
}

Write-Host "`nFinal evidence captured at $target" -ForegroundColor Green
