@echo off
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
  python start.py --upgrade
) else (
  py -3 start.py --upgrade
)
if errorlevel 1 pause
