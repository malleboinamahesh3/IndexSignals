@echo off
title IndexSignals - backup records to GitHub
cd /d "%~dp0app"
rem Saves today's alerts/trades as CSV in records\ and pushes them to GitHub (runs by itself after market close too)
"%~dp0.venv\Scripts\python.exe" -m indexsignals backup --push
echo.
pause
