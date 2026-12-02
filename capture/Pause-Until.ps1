<#
.SYNOPSIS
    Temporarily pauses WinStutterCatcher (stops WPR RAM ring & auto-capture) until a target time or duration.
.EXAMPLE
    .\Pause-Until.ps1 -Minutes 60
.EXAMPLE
    .\Pause-Until.ps1 -Until "23:30"
#>
[CmdletBinding()]
param(
    [int]$Minutes = 0,
    [string]$Until = ''
)

$repoRoot = Split-Path $PSScriptRoot -Parent
$stateDir = Join-Path $repoRoot 'state'
New-Item -ItemType Directory -Path $stateDir -Force | Out-Null
$pauseFile = Join-Path $stateDir 'pause_until.txt'

if ($Until) {
    $target = [datetime]::Parse($Until)
    if ($target -lt (Get-Date)) { $target = $target.AddDays(1) }
} elseif ($Minutes -gt 0) {
    $target = (Get-Date).AddMinutes($Minutes)
} else {
    $target = (Get-Date).AddHours(1)
}

Set-Content -Path $pauseFile -Value $target.ToString('s') -Encoding UTF8

# Best-effort immediate WPR cancel if elevated (PS 5.1 safe)
$prevPref = $ErrorActionPreference
$ErrorActionPreference = 'SilentlyContinue'
try { & wpr.exe -cancel *>$null } catch {}
$ErrorActionPreference = $prevPref

Write-Host "WinStutterCatcher paused until $($target.ToString('yyyy-MM-dd HH:mm:ss'))." -ForegroundColor Yellow
Write-Host "Delete $pauseFile to resume early."
