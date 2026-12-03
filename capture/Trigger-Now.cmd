@echo off
setlocal
powershell -NoProfile -Command "if (Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { @echo off
setlocal
powershell -NoProfile -Command "if (Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*stutter_monitor.py*' }) { exit 0 } else { exit 1 }"
if errorlevel 1 (
  echo [WinFlightRecorder] Recorder is NOT running yet!
  echo Please double-click "1-Install-And-Start.cmd" first to start the RAM ring buffer.
  echo Once started, double-click this script anytime a glitch occurs to dump the last 10-22 minutes.
  echo.
  pause
  exit /b 1
)

set "STATE_DIR=%~dp0..\state"
if not exist "%STATE_DIR%" mkdir "%STATE_DIR%"
echo manual > "%STATE_DIR%\trigger.now"
echo [WinFlightRecorder] Manual capture triggered! Check the outputs\ folder in 5-10 seconds.
timeout /t 3 >nul
.Name -like 'python*' -and @echo off
setlocal
powershell -NoProfile -Command "if (Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*stutter_monitor.py*' }) { exit 0 } else { exit 1 }"
if errorlevel 1 (
  echo [WinFlightRecorder] Recorder is NOT running yet!
  echo Please double-click "1-Install-And-Start.cmd" first to start the RAM ring buffer.
  echo Once started, double-click this script anytime a glitch occurs to dump the last 10-22 minutes.
  echo.
  pause
  exit /b 1
)

set "STATE_DIR=%~dp0..\state"
if not exist "%STATE_DIR%" mkdir "%STATE_DIR%"
echo manual > "%STATE_DIR%\trigger.now"
echo [WinFlightRecorder] Manual capture triggered! Check the outputs\ folder in 5-10 seconds.
timeout /t 3 >nul
.CommandLine -like '*stutter_monitor.py*' }) { exit 0 } else { exit 1 }"
if errorlevel 1 (
  echo [WinFlightRecorder] Recorder is NOT running yet!
  echo Please double-click "1-Install-And-Start.cmd" first to start the RAM ring buffer.
  echo Once started, double-click this script anytime a glitch occurs to dump the last 10-22 minutes.
  echo.
  pause
  exit /b 1
)

set "STATE_DIR=%~dp0..\state"
if not exist "%STATE_DIR%" mkdir "%STATE_DIR%"
echo manual > "%STATE_DIR%\trigger.now"
echo [WinFlightRecorder] Manual capture triggered! Check the outputs\ folder in 5-10 seconds.
timeout /t 3 >nul
