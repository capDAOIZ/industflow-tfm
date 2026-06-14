param(
    [string]$DeliveryRoot = "..\Entrega_TFM_Mario_Garrido_Martin",
    [string]$DataPath = "..\bundle\data",
    [string]$EvidencePath = "delivery-evidence",
    [string]$ZipPath = "..\Entrega_TFM_Mario_Garrido_Martin.zip"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$delivery = [IO.Path]::GetFullPath((Join-Path $root $DeliveryRoot))
$data = [IO.Path]::GetFullPath((Join-Path $root $DataPath))
$evidence = [IO.Path]::GetFullPath((Join-Path $root $EvidencePath))
$zip = [IO.Path]::GetFullPath((Join-Path $root $ZipPath))
$projectTarget = Join-Path $delivery "proyecto\industflow-analytics-starter"
$dataTarget = Join-Path $delivery "bundle\data"
$memoryTarget = Join-Path $delivery "memoria"
$evidenceTarget = Join-Path $delivery "evidencias"

if ($delivery.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Delivery root must be outside the source project."
}
if (-not (Test-Path $data)) { throw "Historical data directory not found: $data" }
if (-not (Test-Path $evidence)) { throw "Frozen evidence directory not found: $evidence" }

$required = @(
    "LEEME_PRIMERO.md",
    "dist\TFM_Mario_Garrido_Martin.pdf",
    "scripts\bootstrap.ps1",
    "scripts\verify-delivery.ps1"
)
foreach ($relative in $required) {
    if (-not (Test-Path (Join-Path $root $relative))) {
        throw "Required delivery source is missing: $relative"
    }
}
foreach ($name in @(
    "verificacion_completa.txt", "salud_fuente.json", "auditoria.json",
    "evaluacion_tecnica.json", "salud_aplicacion.json"
)) {
    if (-not (Test-Path (Join-Path $evidence $name))) {
        throw "Required frozen evidence is missing: $name"
    }
}

if (Test-Path $delivery) {
    $resolved = (Resolve-Path $delivery).Path
    if ($resolved -ne $delivery) { throw "Unexpected delivery cleanup path: $resolved" }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
New-Item -ItemType Directory -Path $projectTarget,$dataTarget,$memoryTarget,$evidenceTarget -Force | Out-Null

Write-Host "Copying clean project..."
$excludeDirectories = @(".git", ".venv", ".pytest_cache", "__pycache__", "dist", "delivery-evidence", "review")
$excludeFiles = @(".env", "*.pyc", "*.pyo", "*.aux", "*.bbl", "*.blg", "*.log", "*.lof", "*.lot", "*.out", "*.toc")
$arguments = @($root, $projectTarget, "/E", "/R:2", "/W:1", "/NFL", "/NDL", "/NJH", "/NJS", "/NP", "/XD") +
    $excludeDirectories + @("/XF") + $excludeFiles
& robocopy @arguments | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Project copy failed with robocopy exit code $LASTEXITCODE." }

$dataFiles = @(Get-ChildItem -LiteralPath $data -File -Filter "platform_*.jsonl" |
    Where-Object { -not $_.Name.StartsWith("._") })
if ($dataFiles.Count -ne 7) {
    throw "Expected exactly seven historical JSONL files; found $($dataFiles.Count)."
}
Write-Host "Copying historical data..."
foreach ($file in $dataFiles) {
    Copy-Item -LiteralPath $file.FullName -Destination $dataTarget
}

Copy-Item -LiteralPath (Join-Path $root "LEEME_PRIMERO.md") -Destination $delivery
Copy-Item -LiteralPath (Join-Path $root "dist\TFM_Mario_Garrido_Martin.pdf") -Destination $memoryTarget
Get-ChildItem -LiteralPath $evidence -Force | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $evidenceTarget -Recurse
}

$manifestPath = Join-Path $evidenceTarget "manifest.json"
$hashPath = Join-Path $evidenceTarget "SHA256SUMS.txt"
$filesBeforeManifest = @(Get-ChildItem -LiteralPath $delivery -Recurse -File |
    Where-Object { $_.FullName -notin @($manifestPath, $hashPath) })
$manifest = @{
    contractVersion = "tfm_delivery_manifest_v1"
    createdAt = (Get-Date).ToUniversalTime().ToString("o")
    student = "Mario Garrido Martin"
    files = @($filesBeforeManifest | ForEach-Object {
        @{
            path = $_.FullName.Substring($delivery.Length + 1).Replace("\", "/")
            bytes = $_.Length
            sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        }
    } | Sort-Object path)
}
$manifest | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $manifestPath -Encoding utf8
$manifest.files | ForEach-Object { "$($_.sha256)  $($_.path)" } |
    Set-Content -LiteralPath $hashPath -Encoding ascii

& (Join-Path $projectTarget "scripts\verify-delivery.ps1") -DeliveryRoot $delivery -SkipZipCheck

if (Test-Path $zip) { Remove-Item -LiteralPath $zip -Force }
Write-Host "Creating complete ZIP; this can take several minutes..."
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory(
    $delivery, $zip, [IO.Compression.CompressionLevel]::Optimal, $true
)

& (Join-Path $projectTarget "scripts\verify-delivery.ps1") -DeliveryRoot $delivery -ZipPath $zip
Write-Host "`nDelivery ready:`n$delivery`n$zip" -ForegroundColor Green
