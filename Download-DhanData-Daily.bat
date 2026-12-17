@echo off
rem 17-Dec: run by the "IndexSignals Dhan daily" task every morning (07:45 Mon-Sat). No pause - it closes by itself.
rem Fetches only recent missing days (wide strikes, ATM+-10); empty answers for the last 7 days are asked again next time.
rem Output goes to logs\dhan_daily.log; Telegram tells you about new days or an expired Dhan token.
title IndexSignals - Dhan daily download
cd /d "%~dp0app"
if not exist "%~dp0logs" mkdir "%~dp0logs"
if not exist "%~dp0.venv\Scripts\python.exe" exit /b 1
"%~dp0.venv\Scripts\python.exe" -m indexsignals dhan daily >> "%~dp0logs\dhan_daily.log" 2>&1
