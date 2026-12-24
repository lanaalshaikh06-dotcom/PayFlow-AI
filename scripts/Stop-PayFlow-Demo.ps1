<#  Stops only the processes recorded by Start-PayFlow-Demo.ps1 (and their children).  #>
$ErrorActionPreference = 'Stop'
$onWindows = $env:OS -eq 'Windows_NT'
$runtime = Join-Path (Split-Path -Parent $PSScriptRoot) '.payflow-runtime'
$state = Join-Path $runtime 'state.json'
if (-not (Test-Path $state)) { Write-Host "Nothing to stop."; exit 0 }

$failed = $false
$entries = Get-Content -Raw -Path $state | ConvertFrom-Json
foreach ($entry in @($entries)) {
    $p = Get-Process -Id $entry.id -ErrorAction SilentlyContinue
    if (-not $p) { Write-Host "$($entry.name): already stopped."; continue }
    # A reused PID has a different start time, so it is never touched.
    if ([math]::Abs($p.StartTime.ToUniversalTime().Ticks - [int64]$entry.started) -gt 10000000) {
        Write-Host "$($entry.name): PID $($entry.id) now belongs to another process; skipped."
        continue
    }
    if ($onWindows) { & taskkill.exe /PID $p.Id /T /F | Out-Null } else { $p.Kill($true) }
    if ($p.WaitForExit(10000)) { Write-Host "$($entry.name): stopped." }
    else { Write-Host "$($entry.name): still running (PID $($p.Id))." ; $failed = $true }
}
if ($failed) { exit 1 }
Remove-Item -Path $state
exit 0
