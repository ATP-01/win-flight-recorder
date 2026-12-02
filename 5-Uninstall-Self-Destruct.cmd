@echo off
setlocal
title Win Flight Recorder - Uninstall (Self-Destruct)

echo Requesting Administrator permission to stop WPR and remove Scheduled Task...
echo (Your captured .etl files in outputs\ will be preserved.)
powershell -NoProfile -Command ^
  "Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList '-NoProfile -ExecutionPolicy Bypass -Command \"& ''%~dp0capture\Self-Destruct.ps1''; Write-Host ''''; Read-Host ''Press Enter to close''\"'"
