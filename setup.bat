@echo off
rem Run once. Creates a private Python environment and installs what Semesterly needs.
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>nul
if errorlevel 1 (
  echo Semesterly needs Python 3.11 or newer. Install it from https://www.python.org/downloads/
  echo Tick "Add Python to PATH" in the installer, then run setup.bat again.
  if not "%1"=="quiet" pause
  exit /b 1
)
if not exist .venv\Scripts\python.exe %PY% -m venv .venv || exit /b 1
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -q -r web\requirements-dev.txt || exit /b 1
echo Setup is done. Double-click run.bat to start Semesterly.
if not "%1"=="quiet" pause
