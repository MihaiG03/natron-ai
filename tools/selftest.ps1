<#
.SYNOPSIS
    End-to-end proof that the Natron AI V2 watcher works.

.DESCRIPTION
    Drops a job into <queue>\pending, runs the headless watcher until the queue
    drains, then checks that

      1. the job file moved to done\ with status "completed",
      2. every task produced output files that exist and are non-empty,
      3. the rendered frames really carry an alpha channel,
      4. pending\ and processing\ are empty afterwards.

    Exits 0 only if all four hold.

.EXAMPLE
    .\selftest.ps1 -Natron "C:\Program Files\Natron"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Natron,
    [string]$Work = (Join-Path $env:TEMP "natronai-v2-selftest"),
    [switch]$KeepWork,
    [switch]$FullLength
)

$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent
$engine = Join-Path $repo "src"

function Fail($message) {
    Write-Host "FAIL: $message" -ForegroundColor Red
    exit 1
}

$renderer = Join-Path $Natron "bin\NatronRenderer.exe"
$python = Join-Path $Natron "bin\natron-python.exe"
foreach ($required in @($renderer, $python)) {
    if (-not (Test-Path $required)) { Fail "not found: $required" }
}

# --- clean workspace --------------------------------------------------------
if (Test-Path $Work) { Remove-Item $Work -Recurse -Force }
$queue = Join-Path $Work "_queue"
$out = Join-Path $Work "_output"
New-Item -ItemType Directory -Force -Path (Join-Path $queue "pending"), $out | Out-Null
Write-Host "Workspace: $Work" -ForegroundColor Cyan

# --- 1. write a job ---------------------------------------------------------
$makeArgs = @((Join-Path $PSScriptRoot "make_test_job.py"),
              "--queue", $queue, "--output", $out)
if (-not $FullLength) { $makeArgs += "--short" }
$env:PATH = (Join-Path $Natron "bin") + ";" + $env:PATH
# natron-python.exe is a GUI-subsystem binary: PowerShell neither waits for it
# nor sets $LASTEXITCODE unless its output is consumed by the pipeline. Every
# call below is therefore piped, and judged by its effect on disk.
(& $python @makeArgs 2>&1 | Out-String) | Write-Host

$jobCount = @(Get-ChildItem (Join-Path $queue "pending") -Filter *.json).Count
if ($jobCount -ne 1) { Fail "make_test_job.py did not produce exactly 1 pending job (found $jobCount)" }

# --- 2. run the watcher until the queue drains ------------------------------
Write-Host "`nRunning watcher..." -ForegroundColor Cyan
$env:OFX_PLUGIN_PATH = Join-Path $Natron "Plugins\OFX\Natron"
$env:NATRONAI_FONT_DIR = Join-Path $Natron "Resources\Fonts"
$env:NATRONAI_HOME = $engine
$env:NATRONAI_QUEUE_DIR = $queue
$env:NATRONAI_ONCE = "1"
& $renderer -t (Join-Path $engine "watcher_main.py") 2>&1 |
    Select-String -Pattern "INFO|WARN|ERROR|exited" |
    ForEach-Object { Write-Host "  $_" }

# --- 3. the job must have landed in done\ -----------------------------------
Write-Host "`nChecking queue state..." -ForegroundColor Cyan
$stillPending = @(Get-ChildItem (Join-Path $queue "pending") -Filter *.json -ErrorAction SilentlyContinue)
$stillClaimed = @(Get-ChildItem (Join-Path $queue "processing") -File -ErrorAction SilentlyContinue)
$failed = @(Get-ChildItem (Join-Path $queue "failed") -Filter *.json -ErrorAction SilentlyContinue)
$done = @(Get-ChildItem (Join-Path $queue "done") -Filter *.json -ErrorAction SilentlyContinue)

if ($failed.Count -gt 0) {
    Write-Host (Get-Content $failed[0].FullName -Raw)
    Fail "job landed in failed\"
}
if ($done.Count -ne 1) { Fail "expected 1 job in done\, found $($done.Count)" }
if ($stillPending.Count -ne 0) { Fail "pending\ is not empty" }
if ($stillClaimed.Count -ne 0) { Fail "processing\ is not empty - a claim leaked" }
Write-Host "  done\$($done[0].Name)" -ForegroundColor Green

$record = Get-Content $done[0].FullName -Raw | ConvertFrom-Json
if ($record.status -ne "completed") { Fail "status is '$($record.status)'" }

# --- 4. every declared output must exist and be non-empty -------------------
Write-Host "`nChecking declared outputs..." -ForegroundColor Cyan
$total = 0
foreach ($task in $record.tasks) {
    if ($task.status -ne "completed") { Fail "task $($task.id) status is '$($task.status)'" }
    if (-not $task.outputs -or $task.outputs.Count -eq 0) { Fail "task $($task.id) declared no outputs" }
    foreach ($file in $task.outputs) {
        if (-not (Test-Path $file)) { Fail "task $($task.id): missing $file" }
        if ((Get-Item $file).Length -le 0) { Fail "task $($task.id): empty $file" }
        $total++
    }
    Write-Host ("  {0,-8} {1,4} file(s)" -f $task.id, $task.outputs.Count) -ForegroundColor Green
}
Write-Host "  $total output file(s) verified"

if ($record.warnings) {
    Write-Host "`nWarnings recorded in the job:" -ForegroundColor Yellow
    $record.warnings | ForEach-Object { Write-Host "  - $_" -ForegroundColor Yellow }
}

# --- 5. the frames must really have alpha -----------------------------------
Write-Host "`nChecking alpha channel..." -ForegroundColor Cyan
$alpha = & $python (Join-Path $PSScriptRoot "verify_alpha.py") $out 2>&1 | Out-String
Write-Host $alpha
if ($alpha -notmatch "(\d+) problem\(s\)") { Fail "verify_alpha.py produced no verdict" }
if ([int]$Matches[1] -ne 0) { Fail "alpha verification reported $($Matches[1]) problem(s)" }

$movs = @(Get-ChildItem $out -Filter *.mov -Recurse -ErrorAction SilentlyContinue)
if ($movs.Count -gt 0) {
    Write-Host "`n$($movs.Count) .mov file(s) produced:" -ForegroundColor Green
    $movs | ForEach-Object { Write-Host ("  {0}  {1:N0} bytes" -f $_.Name, $_.Length) }
} else {
    Write-Host "`nNo .mov produced - ffmpeg.exe was not found, so the PNG" -ForegroundColor Yellow
    Write-Host "sequences above are the deliverable. See BUILD.md." -ForegroundColor Yellow
}

if (-not $KeepWork) {
    Remove-Item $Work -Recurse -Force -ErrorAction SilentlyContinue
} else {
    Write-Host "`nWorkspace kept at $Work"
}

Write-Host "`nSELF-TEST PASSED" -ForegroundColor Green
exit 0
