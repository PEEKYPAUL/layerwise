@echo off
rem Run LayerWise from the project venv. First time: setup.cmd
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo No venv found. Run setup.cmd first.
    exit /b 1
)
set PYTHONPATH=%~dp0src
".venv\Scripts\python.exe" -m layerwise %*
