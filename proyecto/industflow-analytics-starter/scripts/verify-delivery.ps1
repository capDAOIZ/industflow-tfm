param(
    [Parameter(Mandatory = $true)]
    [string]$DeliveryRoot,
    [string]$ZipPath,
    [switch]$SkipZipCheck
)

$ErrorActionPreference = "Stop"
$delivery = [IO.Path]::GetFullPath($DeliveryRoot)
if (-not (Test-Path $delivery)) { throw "Delivery root not found: $delivery" }

$required = @(
    "LEEME_PRIMERO.md",
    "memoria\TFM_Mario_Garrido_Martin.pdf",
    "proyecto\industflow-analytics-starter\README.md",
    "proyecto\industflow-analytics-starter\QUICKSTART.md",
    "proyecto\industflow-analytics-starter\scripts\bootstrap.ps1",
    "proyecto\industflow-analytics-starter\scripts\setup-ollama.ps1",
    "bundle\data\platform_products.jsonl",
    "bundle\data\platform_products_steps.jsonl",
    "evidencias\verificacion_completa.txt",
    "evidencias\salud_fuente.json",
    "evidencias\auditoria.json",
    "evidencias\evaluacion_tecnica.json",
    "evidencias\manifest.json",
    "evidencias\SHA256SUMS.txt"
)
foreach ($relative in $required) {
    if (-not (Test-Path (Join-Path $delivery $relative))) {
        throw "Required delivery file is missing: $relative"
    }
}

$jsonl = @(Get-ChildItem -LiteralPath (Join-Path $delivery "bundle\data") -File -Filter "platform_*.jsonl")
if ($jsonl.Count -ne 7) { throw "Delivery must contain exactly seven historical JSONL files." }

$forbiddenNames = @(".git", ".venv", ".pytest_cache", "__pycache__", ".env")
$forbidden = @(Get-ChildItem -LiteralPath $delivery -Force -Recurse |
    Where-Object { $forbiddenNames -contains $_.Name -or $_.Extension -in @(".pyc", ".pyo") })
if ($forbidden) {
    throw "Forbidden delivery artifacts found: $($forbidden.FullName -join ', ')"
}

$project = Join-Path $delivery "proyecto\industflow-analytics-starter"
$textFiles = @(Get-ChildItem -LiteralPath $delivery -Recurse -File |
    Where-Object {
        ($_.Extension -in @(".md", ".txt", ".ps1", ".py", ".toml", ".yml", ".yaml", ".json", ".tex")) -and
        ($_.Length -lt 10MB)
    })
$personalRoot = "C:" + "\Users\" + "zapaf"
$personalPaths = @($textFiles | Select-String -SimpleMatch $personalRoot -List)
if ($personalPaths) {
    throw "Personal absolute paths found in delivery: $($personalPaths.Path -join ', ')"
}

$errors = @()
Get-ChildItem -LiteralPath (Join-Path $project "scripts") -Filter "*.ps1" | ForEach-Object {
    $tokens = $null
    $parseErrors = $null
    [Management.Automation.Language.Parser]::ParseFile(
        $_.FullName, [ref]$tokens, [ref]$parseErrors
    ) | Out-Null
    if ($parseErrors) { $errors += $parseErrors }
}
if ($errors) { throw "PowerShell syntax validation failed: $($errors.Message -join '; ')" }

$manifest = Get-Content -LiteralPath (Join-Path $delivery "evidencias\manifest.json") -Raw | ConvertFrom-Json
foreach ($entry in $manifest.files) {
    $path = Join-Path $delivery ($entry.path.Replace("/", "\"))
    if (-not (Test-Path $path)) { throw "Manifest file is missing: $($entry.path)" }
    $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($hash -ne $entry.sha256) { throw "Manifest hash mismatch: $($entry.path)" }
}

$readme = Get-Content -LiteralPath (Join-Path $delivery "LEEME_PRIMERO.md") -Raw
if ($readme -notmatch [regex]::Escape("..\..\bundle\data")) {
    throw "LEEME_PRIMERO.md does not contain the packaged historical data path."
}
if (-not (Test-Path (Join-Path $project "..\..\bundle\data"))) {
    throw "The bootstrap historical data path does not resolve inside the delivery."
}

if (-not $SkipZipCheck) {
    if (-not $ZipPath) { throw "ZipPath is required unless SkipZipCheck is used." }
    $zip = [IO.Path]::GetFullPath($ZipPath)
    if (-not (Test-Path $zip)) { throw "Delivery ZIP not found: $zip" }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead($zip)
    try {
        $zipFiles = @($archive.Entries | Where-Object { -not $_.FullName.EndsWith("/") })
        $folderFiles = @(Get-ChildItem -LiteralPath $delivery -Recurse -File)
        if ($zipFiles.Count -ne $folderFiles.Count) {
            throw "ZIP/file count mismatch: zip=$($zipFiles.Count), folder=$($folderFiles.Count)"
        }
    } finally {
        $archive.Dispose()
    }

    $extractRoot = Join-Path $env:TEMP "tfm-delivery-verify-$PID"
    if (Test-Path $extractRoot) { Remove-Item -LiteralPath $extractRoot -Recurse -Force }
    New-Item -ItemType Directory -Path $extractRoot | Out-Null
    try {
        [IO.Compression.ZipFile]::ExtractToDirectory($zip, $extractRoot)
        $extractedDelivery = Join-Path $extractRoot (Split-Path $delivery -Leaf)
        if (-not (Test-Path $extractedDelivery)) {
            throw "ZIP does not contain the expected top-level delivery folder."
        }
        $folderMap = @{}
        foreach ($file in Get-ChildItem -LiteralPath $delivery -Recurse -File) {
            $relative = $file.FullName.Substring($delivery.Length + 1)
            $folderMap[$relative] = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
        }
        foreach ($file in Get-ChildItem -LiteralPath $extractedDelivery -Recurse -File) {
            $relative = $file.FullName.Substring($extractedDelivery.Length + 1)
            if (-not $folderMap.ContainsKey($relative)) {
                throw "Unexpected file in ZIP: $relative"
            }
            $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
            if ($hash -ne $folderMap[$relative]) {
                throw "ZIP content mismatch: $relative"
            }
            $folderMap.Remove($relative)
        }
        if ($folderMap.Count) {
            throw "Files missing from ZIP: $($folderMap.Keys -join ', ')"
        }
    } finally {
        if (Test-Path $extractRoot) { Remove-Item -LiteralPath $extractRoot -Recurse -Force }
    }
}

Write-Host "Delivery validation: PASS ($($manifest.files.Count) hashed files)" -ForegroundColor Green
