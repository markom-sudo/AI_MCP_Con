@echo off
title Stop Gemini-JSON-MCP

echo ========================================
echo       STOP GEMINI-JSON-MCP
echo ========================================
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
 "$connections = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue; ^
 $pids = @($connections | Select-Object -ExpandProperty OwningProcess -Unique); ^
 if ($pids.Count -eq 0) { Write-Host '[INFO] Server tidak sedang berjalan.' -ForegroundColor Yellow; exit 0 }; ^
 foreach ($processId in $pids) { ^
   Write-Host ('[STOP] Menghentikan PID ' + $processId); ^
   & taskkill.exe /PID $processId /T /F ^
 }"

echo.
echo Proses penghentian selesai.
timeout /t 3 >nul