@echo off
setlocal
set "STATE_DIR=%~dp0..\state"
if not exist "%STATE_DIR%" mkdir "%STATE_DIR%"
echo manual > "%STATE_DIR%\trigger.now"
echo [WinStutterCatcher] Manual capture triggered! Check the outputs folder in 5-10 seconds.
timeout /t 3 >nul
