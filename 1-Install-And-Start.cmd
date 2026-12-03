@echo off
setlocal
title Win Flight Recorder - Install and Start (7-Day Auto-Stop)
where python >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python 3 was not found in PATH.
  echo Install Python 3 easily by running:  winget install Python.Python.3.12
  echo Then reopen and double-click this file again.
  echo.
  pause
  exit /b 1
)
echo Starting Windows Flight Recorder (288 MB RAM-only ring, auto-stops after 7 days)...
echo Requesting Administrator permission to start Windows Performance Recorder (wpr.exe)...
set "PS_SCRIPT=%~dp0capture\Install-StutterCapture.ps1"
powershell -NoProfile -Command "$q=[char]34; $f=$env:PS_SCRIPT; $a='-NoExit -NoProfile -ExecutionPolicy Bypass -File '+$q+$f+$q+' -ExpireDays 7'; Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList $a"
if errorlevel 1 pause
