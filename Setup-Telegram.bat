@echo off
title IndexSignals - Telegram setup
cd /d "%~dp0app"
"%~dp0.venv\Scripts\python.exe" -m indexsignals telegram
echo.
pause
