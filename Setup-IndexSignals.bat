@echo off
title IndexSignals setup
cd /d "%~dp0"
echo IndexSignals setup - run once on a new PC (safe to run again).
echo.

rem ---- 1. find Python 3.10 or newer (py launcher first, then python on PATH)
set PY=
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul && set PY=py -3
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul && set PY=python
if not defined PY (
  echo Python 3.10 or newer was not found.
  echo Install it from https://www.python.org/downloads/  ^(tick "Add python.exe to PATH"^), then run this file again.
  pause
  exit /b 1
)
echo Step 1 of 3: Python found.
%PY% --version

rem ---- 2. private environment inside this folder (.venv) - other Python installs are not touched
echo Step 2 of 3: creating IndexSignals' own Python environment in .venv ...
if not exist "%~dp0.venv\Scripts\python.exe" (
  %PY% -m venv "%~dp0.venv"
  if errorlevel 1 (
    echo Could not create the environment. See README.md - Troubleshooting.
    pause
    exit /b 1
  )
)

echo Step 3 of 3: installing packages (requests, pandas, numpy, flask) ...
"%~dp0.venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check --upgrade pip
"%~dp0.venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r "%~dp0app\requirements.txt"
if errorlevel 1 (
  echo Package install failed - check the internet connection and run this file again.
  pause
  exit /b 1
)
echo.
echo Setup finished.
if not exist "%~dp0settings.local.json" (
  echo Next: Setup-Kite.bat  ^(your Kite Connect API key^), then Setup-Telegram.bat, then Start-IndexSignals.bat
) else (
  echo Next: Start-IndexSignals.bat
)
pause
