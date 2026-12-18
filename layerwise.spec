# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for LayerWise: one-folder, windowed build in dist/LayerWise/.

Build:  .venv\\Scripts\\pyinstaller.exe layerwise.spec --noconfirm     (or build.cmd, which also runs Inno Setup)

What needs care in this stack:
- OCP (OpenCascade), VTK and embree ship their DLLs in delvewheel-style "<name>.libs" folders next to the
  package and register them with os.add_dll_directory at import time. PyInstaller does not see those
  folders, so they are copied in under the same names; the import-time patches then find them unchanged.
  OCP's __init__ also registers vtk.libs without checking it exists, so that folder has to be present.
- OCP is one 100 MB .pyd plus ~320 tiny re-export subpackages (OCP.BRep, OCP.TopoDS, ...), collected whole.
- The embreex extension modules are only imported lazily by trimesh, so they are listed by hand.
- assets/ (logo PNGs, the .ico) is bundled; brand.py looks for it under sys._MEIPASS when frozen.
- Qt: only the modules the app imports are kept; WebEngine, Pdf, Qml, Quick, 3D, Charts, Multimedia and
  the designer tooling are excluded because they alone are several hundred MB.
- matplotlib stays in: pyvista's colour tables import it at load time.
- Debugging a failed start: set LAYERWISE_CONSOLE=1 before building to get a console build that prints
  the traceback instead of the windowed error dialog.
"""
import os
from pathlib import Path
import sysconfig

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

ROOT = Path(SPECPATH).resolve()
SITE = Path(sysconfig.get_paths()["purelib"])

block_cipher = None

# ---- delvewheel DLL folders, kept under their own names ------------------------------------------
binaries = []
for libs in ("cadquery_ocp.libs", "vtk.libs", "embreex.libs", "mapbox_earcut.libs"):
    folder = SITE / libs
    if folder.is_dir():
        binaries += [(str(p), libs) for p in folder.glob("*.dll")]

# ---- data files --------------------------------------------------------------------------------
datas = [
    (str(ROOT / "assets" / "layerwise.ico"), "assets"),
    (str(ROOT / "assets" / "branding" / "layerwise-logo.png"), str(Path("assets") / "branding")),
    (str(ROOT / "assets" / "branding" / "layerwise-logo-dark.png"), str(Path("assets") / "branding")),
    (str(ROOT / "assets" / "branding" / "layerwise-icon-256.png"), str(Path("assets") / "branding")),
    (str(ROOT / "assets" / "ui"), str(Path("assets") / "ui")),
    (str(ROOT / "assets" / "cheatsheet"), str(Path("assets") / "cheatsheet")),
    (str(ROOT / "assets" / "tutorial"), str(Path("assets") / "tutorial")),
    (str(ROOT / "assets" / "samples"), str(Path("assets") / "samples")),      # File > Import Sample Part
]
# The slicing engine ships inside the app (engine\ in the repo, made by tools\make_engine.py; git-ignored,
# 157 MB). It is copied as data, untouched, into _internal\engine\ and found there by slicer/engine.py.
_engine = ROOT / "engine"
if not (_engine / "orca-slicer.exe").is_file():
    raise SystemExit("engine\\orca-slicer.exe is missing: run  .venv\\Scripts\\python.exe tools\\make_engine.py  first")
datas.append((str(_engine), "engine"))
# embreex reads its own version from package metadata at import time. Without the dist-info the import
# raises, trimesh quietly falls back to its pure-Python ray caster, and the thickness check (rule 10)
# takes minutes on a real part (found 20/10/2026 on a 35k-triangle STL: "stuck at operation 10").
datas += copy_metadata("embreex")

# ---- hidden imports ------------------------------------------------------------------------------
hiddenimports = (
    collect_submodules("OCP")
    + ["embreex", "embreex.rtcore", "embreex.rtcore_scene", "embreex.mesh_construction"]
    + ["pyvistaqt", "manifold3d", "rtree", "shapely", "mapbox_earcut", "lxml", "lxml.etree", "PIL.Image"]
    + ["trimesh.ray.ray_pyembree", "trimesh.exchange.threemf", "trimesh.exchange.obj", "trimesh.exchange.stl"]
    + ["scipy.sparse.csgraph", "scipy.spatial", "scipy.special"]
    + ["vtkmodules.all", "vtkmodules.util.numpy_support", "vtkmodules.qt.QVTKRenderWindowInteractor"]
)

excludes = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtWebChannel",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D",
    "PySide6.QtQuickWidgets", "PySide6.QtQuickControls2", "PySide6.Qt3DCore", "PySide6.Qt3DRender",
    "PySide6.Qt3DExtras", "PySide6.Qt3DInput", "PySide6.Qt3DLogic", "PySide6.Qt3DAnimation", "PySide6.QtCharts",
    "PySide6.QtDataVisualization", "PySide6.QtGraphs", "PySide6.QtGraphsWidgets", "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets", "PySide6.QtSpatialAudio", "PySide6.QtDesigner", "PySide6.QtUiTools",
    "PySide6.QtHelp", "PySide6.QtLocation", "PySide6.QtPositioning", "PySide6.QtBluetooth", "PySide6.QtNfc",
    "PySide6.QtSerialPort", "PySide6.QtSerialBus", "PySide6.QtSensors", "PySide6.QtRemoteObjects",
    "PySide6.QtScxml", "PySide6.QtStateMachine", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtTextToSpeech",
    "PySide6.QtHttpServer", "PySide6.QtNetworkAuth", "PySide6.QtWebSockets", "PySide6.QtAxContainer",
    "tkinter", "IPython", "jupyter", "notebook", "trame", "trame_vtk", "pytest", "setuptools",
]

a = Analysis(
    [str(ROOT / "src" / "layerwise" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

# PyInstaller may also have resolved some of the same DLLs through the .pyd dependency scan and placed
# them at the top level; drop those duplicates so each DLL ships once, inside its .libs folder.
_libs_names = {Path(src).name.lower() for src, dest in binaries}
a.binaries = [b for b in a.binaries if not (Path(b[0]).parent == Path(".") and Path(b[0]).name.lower() in _libs_names)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LayerWise",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=os.environ.get("LAYERWISE_CONSOLE") == "1",
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "layerwise.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="LayerWise",
)
