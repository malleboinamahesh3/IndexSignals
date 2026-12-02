@echo off
title IndexSignals - Phase 1 check
cd /d "%~dp0app"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run Setup-IndexSignals.bat first.
  pause
  exit /b 1
)
set PY="%~dp0.venv\Scripts\python.exe"
%PY% -m indexsignals check
echo.
pause
