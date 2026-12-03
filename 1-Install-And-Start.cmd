@echo off
setlocal
title Win Flight Recorder - Install & Start (7-Day Auto-Stop)

where python >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python 3 was not found in PATH.
  echo Install Python 3 easily by running:
  echo   winget install Python.Python.3.12
  echo Then reopen and double-click this file again.
  echo.
  pause
  exit /b 1
)

echo Starting Windows Flight Recorder (288 MB RAM-only ring, auto-stops after 7 days)...
echo Requesting Administrator permission to start Windows Performance Recorder (wpr.exe)...
powershell -NoProfile -Command ^
  "Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList '-NoProfile -ExecutionPolicy Bypass -Command \"& ''%~dp0capture\Install-StutterCapture.ps1'' -ExpireDays 7; Write-Host ''''; Read-Host ''Press Enter to close''\"'"
