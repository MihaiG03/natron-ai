<#
    Installs the Natron AI V2 engine into a Natron distribution directory.

    Copies the watcher engine to <target>\Resources\NatronAI-V2 and the
    launchers to the distribution root. Existing Natron files are never
    touched, so the same distribution keeps working without the engine.

      .\deploy.ps1 -Target "C:\Program Files\Natron"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Target,
    [switch]$IncludeTools
)

$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent
$src = Join-Path $repo "src"

if (-not (Test-Path (Join-Path $Target "bin\Natron.exe"))) {
    throw "$Target does not look like a Natron distribution (no bin\Natron.exe)"
}

$engine = Join-Path $Target "Resources\NatronAI-V2"
Write-Host "Deploying engine -> $engine" -ForegroundColor Cyan
if (Test-Path $engine) {
    Remove-Item $engine -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $engine | Out-Null

Copy-Item (Join-Path $src "natronai") $engine -Recurse -Force
foreach ($file in @("init.py", "initGui.py", "watcher_main.py")) {
    Copy-Item (Join-Path $src $file) $engine -Force
}
Get-ChildItem $engine -Recurse -Directory -Filter "__pycache__" |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

Write-Host "Deploying launchers -> $Target" -ForegroundColor Cyan
foreach ($file in @("NatronAIV2.bat", "NatronAIV2-Watcher.bat")) {
    Copy-Item (Join-Path $repo "launcher\$file") $Target -Force
}
$exe = Join-Path $repo "dist\NatronAIV2.exe"
if (Test-Path $exe) {
    Copy-Item $exe $Target -Force
    Write-Host "  included NatronAIV2.exe" -ForegroundColor Green
} else {
    Write-Host "  NatronAIV2.exe not built; the .bat launchers will be used" -ForegroundColor Yellow
}

if ($IncludeTools) {
    $toolDir = Join-Path $Target "Tools"
    New-Item -ItemType Directory -Force -Path $toolDir | Out-Null
    Copy-Item (Join-Path $PSScriptRoot "verify_alpha.py") $toolDir -Force
    Copy-Item (Join-Path $PSScriptRoot "make_test_job.py") $toolDir -Force
}

Write-Host "Done." -ForegroundColor Green
Get-ChildItem $engine | Select-Object Mode, Length, Name
