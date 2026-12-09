<#
    Builds NatronAIV2.exe from NatronAIV2.cs using the C# compiler that ships
    with the .NET Framework - present on every Windows 10/11 machine, so this
    needs nothing installed.

    Produces a plain, unpacked, Windows-subsystem PE with the full version
    resource block and app.manifest embedded. No packer, no self-extraction.

    .\build_launcher_csc.ps1 [-OutDir ..\dist]

    For a native (non-.NET) binary instead, use build_launcher.ps1 with
    launcher.c - that needs MinGW or MSVC.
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

$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) {
    throw "csc.exe not found at $csc. Install the .NET Framework 4.x developer " +
          "files, or build the native launcher with build_launcher.ps1."
}

if (-not (Test-Path $OutDir)) {
    New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
}
$exe = Join-Path $OutDir "NatronAIV2.exe"

Write-Host "Building $exe with csc..." -ForegroundColor Cyan
& $csc /nologo /target:winexe /platform:x64 /optimize+ `
    /win32manifest:"app.manifest" `
    /reference:System.Windows.Forms.dll `
    /out:"$exe" "NatronAIV2.cs"
if ($LASTEXITCODE -ne 0) { throw "csc failed" }

Write-Host "Built $exe" -ForegroundColor Green
(Get-Item $exe).VersionInfo |
    Format-List CompanyName, FileDescription, ProductName, FileVersion,
                ProductVersion, LegalCopyright, OriginalFilename
