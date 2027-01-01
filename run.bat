@echo off
rem Starts Semesterly. Use "run.bat dev" to restart it on every Python edit.
cd /d "%~dp0web"
if not exist ..\.venv\Scripts\python.exe (
  echo Run setup.bat first.
  pause
  exit /b 1
)
..\.venv\Scripts\python.exe start.py %*
