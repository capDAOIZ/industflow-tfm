param(
    [string]$Output = "dist\TFM_Mario_Garrido_Martin_Overleaf.zip"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root "docs\tfm"
$target = Join-Path $root $Output
$targetDirectory = Split-Path -Parent $target

if (-not (Test-Path (Join-Path $source "main.tex"))) {
    throw "The LaTeX project was not found at $source."
}

New-Item -ItemType Directory -Path $targetDirectory -Force | Out-Null
if (Test-Path $target) {
    Remove-Item -LiteralPath $target -Force
}

$paths = @(
    (Join-Path $source "main.tex"),
    (Join-Path $source "bibliography.bib"),
    (Join-Path $source "README.md"),
    (Join-Path $source "sections"),
    (Join-Path $source "diagrams"),
    (Join-Path $source "figures")
)
Compress-Archive -Path $paths -DestinationPath $target
Write-Host "Overleaf package created: $target"
