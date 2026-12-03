@echo off
setlocal
set "STATE_DIR=%~dp0..\state"
powershell -NoProfile -Command "$ok=$false; $pf=Join-Path $env:STATE_DIR 'monitor.pid'; if(Test-Path $pf){$id=[int](Get-Content $pf -Raw).Trim(); if(Get-Process -Id $id -ErrorAction SilentlyContinue){$ok=$true}}; if(-not $ok){$t=Get-ScheduledTask -TaskName 'WinStutterCatcher' -ErrorAction SilentlyContinue; if($t -and $t.State -eq 'Running'){$ok=$true}}; if($ok){exit 0}else{exit 1}"
if errorlevel 1 goto :not_running
if not exist "%STATE_DIR%" mkdir "%STATE_DIR%"
echo manual > "%STATE_DIR%\trigger.now"
echo [WinFlightRecorder] Manual capture triggered! Check the outputs\ folder in 5-10 seconds.
timeout /t 3 >nul
exit /b 0
:not_running
echo [WinFlightRecorder] Recorder is NOT running yet!
echo Please double-click 1-Install-And-Start.cmd first to start the RAM ring buffer.
echo Once started, double-click this script anytime a glitch occurs to dump the last 10-22 minutes.
echo.
pause
exit /b 1
