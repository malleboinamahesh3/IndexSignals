@echo off
title IndexSignals - backtest all strategies
cd /d "%~dp0app"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run Setup-IndexSignals.bat first.
  pause
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -m indexsignals backtest 5
echo.
pause
