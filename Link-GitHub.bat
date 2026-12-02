@echo off
title IndexSignals - link this folder to GitHub
cd /d "%~dp0"
rem For a folder that was copied or unzipped (not cloned): connects it to your GitHub repository so that
rem the daily backup (records\) can push and Update-IndexSignals.bat can pull. Your files are kept as they are.
where git >nul 2>nul || (
  echo Git is not installed. Get it from https://git-scm.com/download/win and run this file again.
  pause
  exit /b 1
)
set URL=https://malleboinamahesh3@github.com/malleboinamahesh3/IndexSignals.git
rem Another repository? Run:  Link-GitHub.bat https://github.com/USER/REPO.git
if not "%~1"=="" set URL=%~1
echo Linking to %URL%
if not exist ".git" git init -q -b main
git remote remove origin >nul 2>nul
git remote add origin %URL%
git fetch origin
if errorlevel 1 (
  echo Could not reach %URL% - check the address and your GitHub sign-in.
  pause
  exit /b 1
)
git reset -q origin/main
git branch -q --set-upstream-to=origin/main main
for /f "delims=" %%f in ('git ls-files -d') do git checkout -q -- "%%f"
git config user.name >nul 2>nul || git config user.name "IndexSignals backup"
git config user.email >nul 2>nul || git config user.email "indexsignals@localhost"
echo.
echo Linked. Files that differ from GitHub:
git status --short
echo.
echo Test the backup now (a GitHub sign-in window may open the first time):
cd /d "%~dp0app"
"%~dp0.venv\Scripts\python.exe" -m indexsignals backup --push
pause
