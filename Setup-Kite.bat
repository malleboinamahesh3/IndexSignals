@echo off
title IndexSignals - Kite Connect keys
cd /d "%~dp0app"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run Setup-IndexSignals.bat first.
  pause
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -m indexsignals kite
echo.
pause
