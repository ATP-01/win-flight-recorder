@echo off
setlocal
echo === WinStutterCatcher Status ===
powershell -NoProfile -Command ^
  "$t = Get-ScheduledTask -TaskName 'WinStutterCatcher' -ErrorAction SilentlyContinue; " ^
  "if ($t) { Write-Host ('Task State  : ' + $t.State) } else { Write-Host 'Task State  : Not Installed' }; " ^
  "$p = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*stutter_monitor.py*' }; " ^
  "if ($p) { Write-Host ('Monitor PID : ' + ($p.ProcessId -join ', ')) } else { Write-Host 'Monitor PID : Not Running' }; " ^
  "Write-Host '--- WPR Status ---'; & wpr.exe -status 2>&1; " ^
  "$out = Join-Path (Split-Path '%~dp0' -Parent) 'outputs'; " ^
  "if (Test-Path $out) { Write-Host '--- Captured Traces ---'; Get-ChildItem $out -Filter '*.etl' | Select-Object Name, @{N='MB';E={[math]::Round($_.Length/1MB,2)}}, LastWriteTime | Format-Table -AutoSize }"
pause
