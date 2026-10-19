@echo off
rem Build the LayerWise Licence Maker (Paul's key-issuing program) into dist\LicenceMaker\LicenceMaker.exe.
rem Not part of the customer installer. Copy the folder anywhere and put layerwise_signing.key beside the exe.
setlocal
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" (
    echo No venv found. Run setup.cmd first.
    exit /b 1
)
.venv\Scripts\python.exe -m PyInstaller licence_maker.spec --noconfirm || exit /b 1
echo.
echo Built dist\LicenceMaker\LicenceMaker.exe
echo Put C:\dev\layerwise-keys\layerwise_signing.key next to it (or leave the key where it is; the program looks there too).
