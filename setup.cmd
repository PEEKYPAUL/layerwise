@echo off
rem One-time developer setup: create the venv and install dependencies.
setlocal
cd /d "%~dp0"
py -3.13 -m venv .venv || py -3.12 -m venv .venv || python -m venv .venv
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -e .[dev]
echo.
echo Done. Start the app with run.cmd
