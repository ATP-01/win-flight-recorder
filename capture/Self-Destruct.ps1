<#
.SYNOPSIS
    Cleanly stops and uninstalls WinStutterCatcher while preserving all captured .etl traces.
#>
[CmdletBinding()]
param()

$repoRoot = Split-Path $PSScriptRoot -Parent
$stateDir = Join-Path $repoRoot 'state'
$stopFile = Join-Path $stateDir 'stop.now'

if (Test-Path $stateDir) {
    Set-Content -Path $stopFile -Value 'stop' -Encoding UTF8
    Start-Sleep -Seconds 2
}

# Stop any remaining monitor process
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like '*stutter_monitor.py*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# Remove Scheduled Task
Unregister-ScheduledTask -TaskName 'WinStutterCatcher' -Confirm:$false -ErrorAction SilentlyContinue

# Cancel WPR session safely (PS 5.1 safe)
$prevPref = $ErrorActionPreference
$ErrorActionPreference = 'SilentlyContinue'
try { & wpr.exe -cancel *>$null } catch {}
$ErrorActionPreference = $prevPref

if (Test-Path $stateDir) {
    Remove-Item -Path $stateDir -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "WinStutterCatcher stopped and scheduled task removed." -ForegroundColor Green
Write-Host "Your captured .etl traces in $(Join-Path $repoRoot 'outputs') were preserved."
