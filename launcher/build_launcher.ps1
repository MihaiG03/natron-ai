<#
    Builds NatronAIV2.exe from launcher.c.

    Uses MinGW (windres + gcc) if present, otherwise MSVC (rc + cl) from a
    Developer Command Prompt. Produces a plain, unpacked PE with full version
    resources and the asInvoker manifest embedded - no UPX, no packer.

    .\build_launcher.ps1 [-OutDir ..\dist]
#>
[CmdletBinding()]
param(
    [string]$OutDir
)

$ErrorActionPreference = "Stop"
# $PSScriptRoot is not populated inside param() defaults under Windows
# PowerShell 5.1, so resolve it here instead.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here
if (-not $OutDir) { $OutDir = Join-Path $here "..\dist" }

if (-not (Test-Path $OutDir)) {
    New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
}
$exe = Join-Path $OutDir "NatronAIV2.exe"

$windres = Get-Command windres -ErrorAction SilentlyContinue
$gcc     = Get-Command gcc     -ErrorAction SilentlyContinue
$rc      = Get-Command rc      -ErrorAction SilentlyContinue
$cl      = Get-Command cl      -ErrorAction SilentlyContinue

if ($windres -and $gcc) {
    Write-Host "Building with MinGW..." -ForegroundColor Cyan
    & $windres.Source natronaiv2.rc -O coff -o natronaiv2.res
    if ($LASTEXITCODE -ne 0) { throw "windres failed" }
    & $gcc.Source -O2 -municode -mwindows launcher.c natronaiv2.res `
        -lshlwapi -o $exe
    if ($LASTEXITCODE -ne 0) { throw "gcc failed" }
}
elseif ($rc -and $cl) {
    Write-Host "Building with MSVC..." -ForegroundColor Cyan
    & $rc.Source /nologo natronaiv2.rc
    if ($LASTEXITCODE -ne 0) { throw "rc failed" }
    & $cl.Source /nologo /O2 /DUNICODE /D_UNICODE launcher.c natronaiv2.res `
        /Fe:$exe shlwapi.lib /link /SUBSYSTEM:WINDOWS
    if ($LASTEXITCODE -ne 0) { throw "cl failed" }
}
else {
    throw @"
No C toolchain found.

Install one of:
  * MSYS2 / MinGW-w64  - https://www.msys2.org  (then: pacman -S mingw-w64-x86_64-gcc)
  * Visual Studio Build Tools, and run this from a Developer PowerShell

If you would rather not build the launcher, see BUILD.md for the .bat/.vbs
fallback - the engine itself does not need it.
"@
}

Remove-Item natronaiv2.res -ErrorAction SilentlyContinue
Write-Host "Built $exe" -ForegroundColor Green
(Get-Item $exe).VersionInfo |
    Format-List CompanyName, FileDescription, FileVersion, ProductVersion,
                LegalCopyright, OriginalFilename
