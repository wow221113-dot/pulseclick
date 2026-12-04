@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Get it from https://www.python.org/downloads/
  echo During setup, tick "Add python.exe to PATH", then run this again.
  pause
  exit /b 1
)
set FIRST=0
if not exist .venv (
  python -m venv .venv
  set FIRST=1
)
call .venv\Scripts\activate
pip install -q -r requirements.txt
if "%FIRST%"=="1" python pulseclick.py --shortcut
start "" pythonw pulseclick.py
