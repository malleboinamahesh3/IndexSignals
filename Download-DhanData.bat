@echo off
title IndexSignals - Dhan 5-year options download
cd /d "%~dp0app"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run Setup-IndexSignals.bat first.
  pause
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -m indexsignals dhan download %*
echo.
pause
