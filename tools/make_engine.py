"""Make the `engine\\` bundle LayerWise ships: the smallest set of files from an installed OrcaSlicer that still
slices from the command line.

    .venv\\Scripts\\python.exe tools\\make_engine.py [--from "C:\\Program Files\\OrcaSlicer"] [--version 2.4.2]

What goes in (157 MB for 2.4.2, measured 22/10/2026; the full install is 372 MB):
- every .exe and .dll at the top level except the uninstaller (OrcaSlicer.dll alone is 120 MB), LICENSE.txt;
- resources\\profiles\\Custom.json and resources\\profiles\\Custom\\, the vendor whose generic "MyKlipper <nozzle>
  nozzle" printers our machine preset inherits. The other 132 vendors, the fonts, images, web UI, HMS data and
  translations are the GUI's and are left out.
- VERSION.txt (the engine reports it in its log, or --version) and NOTICE.txt (the AGPL notice).

`engine\\` is git-ignored: 157 MB of binaries do not belong in the repo (and the DLL is over GitHub's 100 MB file
limit). Run this once per checkout, and again when moving to a newer engine release. layerwise.spec refuses to
build without it. Orca is AGPL-3.0: it ships as a separate program with its licence beside it and LayerWise
never links to it, which keeps LayerWise proprietary; that notice is what NOTICE.txt carries.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = Path(r"C:\Program Files\OrcaSlicer")
EXE = "orca-slicer.exe"
MAIN_DLL = "OrcaSlicer.dll"

NOTICE = """This folder holds the slicing engine LayerWise drives for its Print preview.

It is OrcaSlicer {version}, copyright SoftFever and the OrcaSlicer contributors, derived from Bambu Studio
and PrusaSlicer / Slic3r. It is licensed under the GNU Affero General Public License v3 (LICENSE.txt in this
folder). LayerWise runs it as a separate program through its command line and does not link to it or change
it; only the files the command line needs are included. Its complete source code is published by its authors at
https://github.com/SoftFever/OrcaSlicer (release {version}).

LayerWise itself is a separate, proprietary program by CDG 3D TECH and is not covered by that licence.
"""


def engine_version(exe: Path) -> str:
    """Ask the engine. Its binaries carry no version resource, but `--debug 4 --help` run in an empty folder
    writes a log whose first line is "cli mode, Current OrcaSlicer Version 2.4.2"."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            subprocess.run([str(exe), "--debug", "4", "--help"], cwd=tmp, capture_output=True, timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            return ""
        for lg in Path(tmp).glob("*.log"):
            m = re.search(r"Version\s+([0-9][0-9A-Za-z.\-]*)", lg.read_text(errors="replace"))
            if m:
                return m.group(1)
    return ""


def folder_size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="source", type=Path, default=DEFAULT_SOURCE, help="an installed OrcaSlicer folder")
    ap.add_argument("--version", default="", help="engine version to record when the DLL carries none")
    ap.add_argument("--dest", type=Path, default=ROOT / "engine")
    args = ap.parse_args()
    src: Path = args.source
    if not (src / EXE).is_file() or not (src / MAIN_DLL).is_file():
        print(f"{src} does not hold {EXE} and {MAIN_DLL}. Point --from at an installed OrcaSlicer.")
        return 1
    custom = src / "resources" / "profiles" / "Custom"
    if not custom.is_dir():
        print(f"{custom} is missing; the machine preset needs the Custom vendor's generic printers.")
        return 1
    version = args.version or engine_version(src / EXE)
    if not version:
        print("Could not get the engine to report its version; pass --version.")
        return 1

    dest: Path = args.dest
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for p in src.iterdir():
        if p.is_file() and p.suffix.lower() in (".exe", ".dll") and p.name.lower() != "uninstall.exe":
            shutil.copy2(p, dest / p.name)
    lic = src / "LICENSE.txt"
    if lic.is_file():
        shutil.copy2(lic, dest / "LICENSE.txt")
    else:
        print("warning: no LICENSE.txt beside the engine; add the AGPL-3.0 text by hand")
    profiles = dest / "resources" / "profiles"
    profiles.mkdir(parents=True)
    vendor_json = src / "resources" / "profiles" / "Custom.json"
    if vendor_json.is_file():
        shutil.copy2(vendor_json, profiles / "Custom.json")
    shutil.copytree(custom, profiles / "Custom")
    (dest / "VERSION.txt").write_text(version + "\n", encoding="utf-8")
    (dest / "NOTICE.txt").write_text(NOTICE.format(version=version), encoding="utf-8")
    print(f"engine {version} -> {dest}  ({folder_size(dest) / 2**20:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
