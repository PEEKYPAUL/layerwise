@echo off
rem Build the LayerWise Licence Maker (Paul's key-issuing program) into dist\LicenceMaker\LicenceMaker.exe.
rem Not part of the customer installer. Copy the folder anywhere; the signing key stays where it is.
rem NEVER keep the key in dist\LicenceMaker: the next build wipes that folder, and the list of issued keys is
rem written beside whichever key is used, so a second copy of the key starts a second list.
setlocal
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" (
    echo No venv found. Run setup.cmd first.
    exit /b 1
)
.venv\Scripts\python.exe -m PyInstaller licence_maker.spec --noconfirm || exit /b 1
echo.
echo Built dist\LicenceMaker\LicenceMaker.exe
echo It finds the key in C:\dev\layerwise-keys (or where LAYERWISE_SIGNING_KEY points). Do not keep the key in dist.
