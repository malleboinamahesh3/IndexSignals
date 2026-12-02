@echo off
title IndexSignals - stock history download
cd /d "%~dp0app"
echo Downloads 5 years of 1-minute candles for all F^&O stocks (about 45-60 minutes, about 1.5 GB).
echo You can leave it running. If it stops, run it again - it continues where it left off.
echo.
"%~dp0.venv\Scripts\python.exe" -m indexsignals stockhistory 5
echo.
pause
