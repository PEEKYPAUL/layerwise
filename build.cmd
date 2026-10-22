@echo off
rem Build the LayerWise one-folder app (PyInstaller) and, when Inno Setup 6 is installed, the installer.
rem   build.cmd            both steps
rem   build.cmd --no-exe   skip PyInstaller, only rebuild the installer from the existing dist\LayerWise
setlocal EnableDelayedExpansion
cd /d "%~dp0"
rem "(x86)" in an expanded %ProgramFiles(x86)% breaks parenthesised blocks, so it is used via !PF86! below.
set "PF86=%ProgramFiles(x86)%"

if not exist ".venv\Scripts\python.exe" (
    echo No venv found. Run setup.cmd first.
    exit /b 1
)

set "VERSION="
for /f "usebackq delims=" %%v in (`.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, 'src'); import layerwise; print(layerwise.__version__)"`) do set "VERSION=%%v"
if not defined VERSION (
    echo Could not read the version from src\layerwise\__init__.py
    exit /b 1
)
echo LayerWise %VERSION%

if "%~1"=="--no-exe" goto :installer

if not exist "engine\orca-slicer.exe" (
    echo The slicing engine bundle is missing. Make it from an installed OrcaSlicer first:
    echo    .venv\Scripts\python.exe tools\make_engine.py
    exit /b 1
)

.venv\Scripts\python.exe -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo Installing PyInstaller into the venv...
    .venv\Scripts\python.exe -m pip install pyinstaller || exit /b 1
)

echo.
echo === 1/2  PyInstaller: dist\LayerWise\LayerWise.exe ===
.venv\Scripts\python.exe -m PyInstaller layerwise.spec --noconfirm || exit /b 1
echo Built dist\LayerWise\LayerWise.exe

:installer
if not exist "dist\LayerWise\LayerWise.exe" (
    echo dist\LayerWise\LayerWise.exe is missing. Run build.cmd without --no-exe first.
    exit /b 1
)
set "ISCC="
if exist "!PF86!\Inno Setup 6\ISCC.exe" set "ISCC=!PF86!\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"

if not defined ISCC (
    echo.
    echo Inno Setup 6 was not found, so the installer was not built. dist\LayerWise\ is still usable as-is.
    echo ISCC.exe is expected at one of:
    echo    !PF86!\Inno Setup 6\ISCC.exe
    echo    %ProgramFiles%\Inno Setup 6\ISCC.exe
    echo    %LocalAppData%\Programs\Inno Setup 6\ISCC.exe
    echo Install it with:   winget install --id JRSoftware.InnoSetup -e
    echo then run:          build.cmd --no-exe
    exit /b 0
)

echo.
echo === 2/2  Inno Setup: installer\Output\LayerWise-Setup-%VERSION%.exe ===
"!ISCC!" /Q /DAppVersion=%VERSION% "installer\layerwise.iss" || exit /b 1
echo Installer written to installer\Output\LayerWise-Setup-%VERSION%.exe
