@echo off
cd /d "%~dp0app"
"%~dp0.venv\Scripts\python.exe" -m indexsignals dashboard
pause
