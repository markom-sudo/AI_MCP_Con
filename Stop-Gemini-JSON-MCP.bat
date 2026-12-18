@echo off
title Stop Gemini-JSON-MCP
color 0B

echo ========================================
echo       STOP GEMINI-JSON-MCP
echo ========================================
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Stop-Gemini-JSON-MCP.ps1"

echo.
echo ========================================
echo Jendela akan tertutup dalam 3 detik...
echo ========================================

timeout /t 3 /nobreak >nul
exit