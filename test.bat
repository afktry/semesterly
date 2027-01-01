@echo off
rem Runs every test. They use temporary databases and never touch web\data.
cd /d "%~dp0web"
..\.venv\Scripts\python.exe -m pytest tests -n 4 -q %*
