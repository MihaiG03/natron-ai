<#
.SYNOPSIS
    Creates a local code-signing certificate and signs the Natron AI V2 binaries.

.DESCRIPTION
    A self-signed certificate makes Windows stop warning about *this* machine
    (and any machine where the certificate is installed as trusted). It does
    NOT give the binaries public reputation: on a machine that does not trust
    the certificate, SmartScreen behaves exactly as it would for an unsigned
    file. For public distribution you need a certificate from a commercial CA;
    an EV certificate is the only thing that grants SmartScreen reputation
    immediately.

    Run -Create once, then -Sign after every build.

.EXAMPLE
    # 1. create the certificate (once) and trust it on this machine
    .\sign.ps1 -Create -Trust

    # 2. sign everything that was built
    .\sign.ps1 -Sign -Path ..\dist

.NOTES
    -Trust writes to the machine's Trusted Root store and needs an elevated
    shell. Everything else runs as a normal user.
#>
[CmdletBinding(DefaultParameterSetName = "Sign")]
param(
    [Parameter(ParameterSetName = "Create")][switch]$Create,
    [Parameter(ParameterSetName = "Create")][switch]$Trust,
    [Parameter(ParameterSetName = "Sign")][switch]$Sign,
    [string]$Path,
    [string]$Subject = "CN=Natron AI contributors, O=Natron AI contributors",
    [string]$FriendlyName = "Natron AI V2 Code Signing",
    [string]$TimestampUrl = "http://timestamp.digicert.com",
    [int]$ValidYears = 5
)

$ErrorActionPreference = "Stop"
# $PSScriptRoot is not populated inside param() defaults under Windows
# PowerShell 5.1, so resolve it here instead.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Path) { $Path = Join-Path $here "..\dist" }

function Get-SigningCert {
    Get-ChildItem Cert:\CurrentUser\My |
        Where-Object { $_.Subject -eq $Subject -and $_.HasPrivateKey } |
        Sort-Object NotAfter -Descending |
        Select-Object -First 1
}

function Find-SignTool {
    $cmd = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $roots = @("${env:ProgramFiles(x86)}\Windows Kits\10\bin",
               "${env:ProgramFiles}\Windows Kits\10\bin")
    foreach ($root in $roots) {
        if (-not (Test-Path $root)) { continue }
        $found = Get-ChildItem $root -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
                 Where-Object { $_.FullName -match "x64" } |
                 Sort-Object FullName -Descending |
                 Select-Object -First 1
        if ($found) { return $found.FullName }
    }
    return $null
}

if ($Create) {
    $existing = Get-SigningCert
    if ($existing) {
        Write-Host "Certificate already exists: $($existing.Thumbprint)" -ForegroundColor Yellow
        $cert = $existing
    }
    else {
        Write-Host "Creating code-signing certificate..." -ForegroundColor Cyan
        $cert = New-SelfSignedCertificate `
            -Type CodeSigningCert `
            -Subject $Subject `
            -FriendlyName $FriendlyName `
            -CertStoreLocation "Cert:\CurrentUser\My" `
            -KeyExportPolicy Exportable `
            -KeyUsage DigitalSignature `
            -KeyLength 3072 `
            -HashAlgorithm SHA256 `
            -NotAfter (Get-Date).AddYears($ValidYears)
        Write-Host "Created $($cert.Thumbprint)" -ForegroundColor Green
    }

    $pfx = Join-Path $PSScriptRoot "NatronAIV2-CodeSigning.pfx"
    $cer = Join-Path $PSScriptRoot "NatronAIV2-CodeSigning.cer"
    $password = Read-Host "Password to protect the exported .pfx" -AsSecureString
    Export-PfxCertificate -Cert $cert -FilePath $pfx -Password $password | Out-Null
    Export-Certificate  -Cert $cert -FilePath $cer | Out-Null
    Write-Host "Exported:`n  $pfx  (private key - keep this secret)`n  $cer  (public, for import on other machines)" -ForegroundColor Green

    if ($Trust) {
        Write-Host "Installing into Trusted Root (requires elevation)..." -ForegroundColor Cyan
        Import-Certificate -FilePath $cer -CertStoreLocation "Cert:\LocalMachine\Root" | Out-Null
        Import-Certificate -FilePath $cer -CertStoreLocation "Cert:\LocalMachine\TrustedPublisher" | Out-Null
        Write-Host "Trusted on this machine." -ForegroundColor Green
    }
    else {
        Write-Host @"

To trust it on this or another machine, run as Administrator:
  Import-Certificate -FilePath "$cer" -CertStoreLocation Cert:\LocalMachine\Root
  Import-Certificate -FilePath "$cer" -CertStoreLocation Cert:\LocalMachine\TrustedPublisher
"@ -ForegroundColor Yellow
    }
    return
}

if ($Sign) {
    $cert = Get-SigningCert
    if (-not $cert) {
        throw "No code-signing certificate found for $Subject. Run: .\sign.ps1 -Create"
    }
    if (-not (Test-Path $Path)) {
        throw "Nothing to sign at $Path"
    }

    $targets = Get-ChildItem $Path -Recurse -Include *.exe, *.dll -File
    if (-not $targets) {
        throw "No .exe or .dll files under $Path"
    }

    Write-Host "Signing $($targets.Count) file(s) with $($cert.Thumbprint)..." -ForegroundColor Cyan
    $signtool = Find-SignTool
    foreach ($file in $targets) {
        if ($signtool) {
            # signtool can add an RFC 3161 timestamp, which keeps the signature
            # valid after the certificate expires. Set-AuthenticodeSignature
            # cannot always reach a timestamp server, so prefer signtool.
            & $signtool sign /fd SHA256 /td SHA256 /tr $TimestampUrl `
                /sha1 $cert.Thumbprint "$($file.FullName)" | Out-Null
            if ($LASTEXITCODE -ne 0) {
                Write-Warning "signtool failed on $($file.Name)"
                continue
            }
        }
        else {
            Set-AuthenticodeSignature -FilePath $file.FullName -Certificate $cert `
                -HashAlgorithm SHA256 -TimestampServer $TimestampUrl | Out-Null
        }
        $status = (Get-AuthenticodeSignature $file.FullName).Status
        Write-Host ("  {0,-40} {1}" -f $file.Name, $status)
    }
    Write-Host "Done." -ForegroundColor Green
    return
}

Write-Host "Specify -Create (make a certificate) or -Sign (sign a build). See -? for help."
