@echo off
rem Auto start (08:30): stop yesterday's IndexSignals (whatever holds port 8765 dashboard / 8764 single-copy lock), so today's run starts fresh
rem 15-Dec: only before 09:15 - a late run (laptop was off at 08:30, task runs when it is switched on) must never stop a
rem copy you started yourself during the market (it may hold an open position); then it acts like --check
set "HM=0000"
for /f %%h in ('powershell -NoProfile -Command "(Get-Date).ToString('HHmm')"') do set "HM=%%h"
if "%~1"=="--auto" if "%HM%" LSS "0915" (
  for /f "tokens=5" %%p in ('netstat -ano ^| findstr /r ":876[45]" ^| findstr "LISTENING"') do taskkill /PID %%p /T /F >nul 2>&1
  timeout /t 3 /nobreak >nul
)
rem --check (09:10 task): never stops a running copy - starts IndexSignals only if it is not running
title IndexSignals - live alerts
cd /d "%~dp0app"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run Setup-IndexSignals.bat first.
  pause
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -m indexsignals run %*
if "%~1"=="--auto" exit /b
if "%~1"=="--check" exit /b
echo.
pause
