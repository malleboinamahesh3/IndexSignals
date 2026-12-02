@echo off
title TradeAlerts
cd /d "%~dp0"
echo Starting TradeAlerts (first start builds the app, which takes a minute)...
dotnet run -c Release
echo.
echo TradeAlerts has stopped.
pause
