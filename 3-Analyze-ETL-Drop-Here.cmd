@echo off
setlocal EnableDelayedExpansion
title Win Flight Recorder - Zero-ADK ETW Analyzer

where python >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python 3 was not found in PATH.
  echo Install Python 3 easily by running:  winget install Python.Python.3.12
  echo.
  pause
  exit /b 1
)

set "TARGET=%~1"
if "%TARGET%"=="" (
  for /f "delims=" %%F in ('dir /b /a-d /o-d "%~dp0outputs\*.etl" 2^>nul') do (
    set "TARGET=%~dp0outputs\%%F"
    goto :found
  )
)

:found
if "%TARGET%"=="" (
  echo [INFO] No .etl file provided and none found in "%~dp0outputs\".
  echo Tip: Trigger a capture first, or drag-and-drop any .etl file onto this script!
  echo.
  pause
  exit /b 1
)

echo Analyzing: "%TARGET%"
echo (No Windows ADK needed; parsing may take 10-30 seconds for large traces...)
echo.
set "REPORT=%TARGET%.report.txt"
python "%~dp0analyzer\analyze_etl.py" "%TARGET%" > "%REPORT%"
type "%REPORT%"
echo.
echo [Saved report] "%REPORT%"
echo.
pause
