@echo off
setlocal
title Win Flight Recorder - Uninstall (Self-Destruct)
echo Requesting Administrator permission to stop WPR and remove Scheduled Task...
echo (Your captured .etl files in outputs\ will be preserved.)
set "PS_SCRIPT=%~dp0capture\Self-Destruct.ps1"
powershell -NoProfile -Command "$q=[char]34; $f=$env:PS_SCRIPT; $a='-NoExit -NoProfile -ExecutionPolicy Bypass -File '+$q+$f+$q; Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList $a"
if errorlevel 1 pause
