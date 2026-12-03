<#
.SYNOPSIS
    Installs and starts the lightweight Windows Stutter Catcher (288 MB RAM WPR ring + monitor).
.DESCRIPTION
    Requires Administrator privileges so wpr.exe can manage the NT Kernel Logger session.
    Creates a Scheduled Task ("WinStutterCatcher") running at logon and starts it immediately.
    Run Self-Destruct.ps1 at any time to remove everything cleanly while preserving captured traces.
#>
[CmdletBinding()]
param(
    [string]$OutputDir = '',
    [int]$StallThresholdMs = 350,
    [int]$MaxAutoCaptures = 5,
    [int]$ExpireDays = 7
)

$ErrorActionPreference = 'Stop'

# Verify Administrator privileges
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Error "Administrator privileges are required to start Windows Performance Recorder (wpr.exe). Please re-run in an elevated PowerShell."
    exit 1
}

$scriptDir = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
$repoRoot = Split-Path $scriptDir -Parent
if (-not $OutputDir) { $OutputDir = Join-Path $repoRoot 'outputs' }
$wprpPath = Join-Path $repoRoot 'profiles\stutter_ring.wprp'
$monitorPy = Join-Path $scriptDir 'stutter_monitor.py'
$stateDir = Join-Path $repoRoot 'state'

if (-not (Test-Path $wprpPath)) { throw "Missing WPR profile: $wprpPath" }
if (-not (Test-Path $monitorPy)) { throw "Missing monitor script: $monitorPy" }

$cmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
if (-not $cmd) { $cmd = Get-Command python.exe -ErrorAction SilentlyContinue }
if (-not $cmd) { throw "Python 3 not found in PATH. Please install Python 3 first." }
$python = $cmd.Source

New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
New-Item -ItemType Directory -Path $stateDir -Force | Out-Null

# Safely cancel any stale WPR session (PS 5.1 safe)
$prevPref = $ErrorActionPreference
$ErrorActionPreference = 'SilentlyContinue'
try { & wpr.exe -cancel *>$null } catch {}
$ErrorActionPreference = $prevPref

$expireFile = Join-Path $stateDir 'expire_at.txt'
if ($ExpireDays -gt 0) {
    $expireAt = (Get-Date).AddDays($ExpireDays)
    Set-Content -Path $expireFile -Value $expireAt.ToString('s') -Encoding UTF8
} elseif (Test-Path $expireFile) {
    Remove-Item -Path $expireFile -Force -ErrorAction SilentlyContinue
}

$taskName = 'WinStutterCatcher'
$argList = "`"$monitorPy`" --wprp `"$wprpPath`" --out-dir `"$OutputDir`" --state-dir `"$stateDir`" --stall-ms $StallThresholdMs --max-captures $MaxAutoCaptures --expire-days $ExpireDays"

$action = New-ScheduledTaskAction -Execute $python -Argument $argList -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn
$limitDays = if ($ExpireDays -gt 0) { $ExpireDays } else { 30 }
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Days $limitDays) -MultipleInstances IgnoreNew
$taskPrincipal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Principal $taskPrincipal -Force | Out-Null
Start-ScheduledTask -TaskName $taskName

Start-Sleep -Seconds 2
Write-Host "WinStutterCatcher installed and started." -ForegroundColor Green
if ($ExpireDays -gt 0) {
    Write-Host "  Auto-Stop  : $($expireAt.ToString('yyyy-MM-dd HH:mm:ss')) ($ExpireDays days)" -ForegroundColor Yellow
}
Write-Host "  Output Dir : $OutputDir"
Write-Host "  Trigger Now: $(Join-Path $PSScriptRoot 'Trigger-Now.cmd')"
Write-Host "  Status     : $(Join-Path $PSScriptRoot 'Status-Check.cmd')"
Write-Host "  Uninstall  : $(Join-Path $PSScriptRoot 'Self-Destruct.ps1')"
