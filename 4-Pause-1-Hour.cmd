@echo off
setlocal
title Win Flight Recorder - Pause for 1 Hour

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0capture\Pause-Until.ps1" -Minutes 60
echo.
pause
