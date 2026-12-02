@echo off
title IndexSignals - update
cd /d "%~dp0"
rem Gets the newest code from GitHub. Your settings, database and stock history are not touched.
git pull --ff-only
if errorlevel 1 (
  echo Update failed. Is Git installed, and is this folder a clone of the GitHub repository? See README.md.
  pause
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r "%~dp0app\requirements.txt"
echo Updated.
pause
