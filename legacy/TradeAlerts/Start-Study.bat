@echo off
title TradeAlerts study
cd /d "%~dp0"
echo Downloading about 2 years of 1-minute history for the research study.
echo This takes about 30-40 minutes. You can keep the normal TradeAlerts window open.
dotnet run -c Release -- study --days 730
echo.
echo Study finished. The file is in Documents\TradeAlerts\reports (study_....zip).
pause
