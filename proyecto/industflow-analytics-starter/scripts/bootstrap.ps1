param(
    [switch]$ImportSource,
    [string]$DataPath = ".\data",
    [ValidateSet("fast", "full", "none")]
    [string]$Verification = "full",
    [bool]$StartServer = $true,
    [int]$Port = 8010,
    [ValidateSet("Ask", "Install", "Skip")]
    [string]$OllamaMode = "Ask",
    [switch]$SkipModelPull,
    [switch]$ForceDependencyInstall
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "Industflow automated bootstrap" -ForegroundColor Cyan
Write-Host "Protected source: mip | Writable demo: mip_demo"

$setup = @{
    ImportSource = $ImportSource
    DataPath = $DataPath
    OllamaMode = $OllamaMode
    SkipModelPull = $SkipModelPull
    ForceDependencyInstall = $ForceDependencyInstall
}
& "$PSScriptRoot\setup.ps1" @setup
if ($LASTEXITCODE -ne 0) { throw "Setup stage failed." }

if ($Verification -eq "fast") {
    & "$PSScriptRoot\verify-fast.ps1"
    if ($LASTEXITCODE -ne 0) { throw "Fast verification stage failed." }
} elseif ($Verification -eq "full") {
    & "$PSScriptRoot\verify-full.ps1"
    if ($LASTEXITCODE -ne 0) { throw "Full verification stage failed." }
}

if ($StartServer) {
    & "$PSScriptRoot\start-demo.ps1" -Port $Port
    if ($LASTEXITCODE -ne 0) { throw "Server stage failed." }
} else {
    Write-Host "`nBootstrap complete. Start later with .\scripts\start-demo.ps1" -ForegroundColor Green
}
