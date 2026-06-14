$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$tfm = Join-Path $root "docs\tfm"
$bin = Join-Path $env:LOCALAPPDATA "Programs\MiKTeX\miktex\bin\x64"

if (-not (Test-Path (Join-Path $bin "pdflatex.exe"))) {
    throw "MiKTeX pdflatex was not found at $bin."
}

Push-Location $tfm
try {
    & "$bin\pdflatex.exe" -enable-installer -interaction=nonstopmode -halt-on-error main.tex
    if ($LASTEXITCODE -ne 0) { throw "First LaTeX compilation failed." }
    & "$bin\bibtex.exe" main
    if ($LASTEXITCODE -ne 0) { throw "BibTeX compilation failed." }
    & "$bin\pdflatex.exe" -enable-installer -interaction=nonstopmode -halt-on-error main.tex
    if ($LASTEXITCODE -ne 0) { throw "Second LaTeX compilation failed." }
    & "$bin\pdflatex.exe" -enable-installer -interaction=nonstopmode -halt-on-error main.tex
    if ($LASTEXITCODE -ne 0) { throw "Final LaTeX compilation failed." }
} finally {
    Pop-Location
}

$dist = Join-Path $root "dist"
New-Item -ItemType Directory -Path $dist -Force | Out-Null
Copy-Item (Join-Path $tfm "main.pdf") (Join-Path $dist "TFM_Mario_Garrido_Martin.pdf") -Force
Write-Host "TFM PDF created: $(Join-Path $dist 'TFM_Mario_Garrido_Martin.pdf')"
