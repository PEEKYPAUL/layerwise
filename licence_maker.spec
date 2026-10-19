# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the LayerWise Licence Maker (Paul's key-issuing program; NOT shipped to customers).

Build:  tools\\build_licence_maker.cmd   ->  dist\\LicenceMaker\\LicenceMaker.exe
Small: PySide6 widgets + cryptography, no VTK / OpenCascade. Put layerwise_signing.key beside the exe.
"""
from pathlib import Path

ROOT = Path(SPECPATH).resolve()

datas = [
    (str(ROOT / "assets" / "layerwise.ico"), "assets"),
    (str(ROOT / "assets" / "ui"), str(Path("assets") / "ui")),
]

excludes = [
    "vtk", "vtkmodules", "pyvista", "pyvistaqt", "OCP", "trimesh", "scipy", "numpy", "matplotlib", "PIL",
    "embreex", "manifold3d", "shapely", "rtree", "lxml", "tkinter",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtPdf", "PySide6.QtQml", "PySide6.QtQuick",
    "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtMultimedia", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
    "PySide6.QtNetwork", "PySide6.QtSvg", "PySide6.QtPrintSupport",
]

a = Analysis(
    [str(ROOT / "tools" / "licence_maker.py")],
    pathex=[str(ROOT / "src"), str(ROOT / "tools")],
    binaries=[],
    datas=datas,
    hiddenimports=["cryptography.hazmat.primitives.asymmetric.ed25519"],
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="LicenceMaker",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "assets" / "layerwise.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="LicenceMaker")
