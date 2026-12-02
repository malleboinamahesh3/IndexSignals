@echo off
rem Auto start (09:00): stop yesterday's IndexSignals (whatever holds the dashboard port 8765), so today's run starts fresh
if "%~1"=="--auto" (
  for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8765" ^| findstr "LISTENING"') do taskkill /PID %%p /T /F >nul 2>&1
  timeout /t 3 /nobreak >nul
)
title IndexSignals - live alerts
cd /d "%~dp0app"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run Setup-IndexSignals.bat first.
  pause
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -m indexsignals run %*
if "%~1"=="--auto" exit /b
echo.
pause
