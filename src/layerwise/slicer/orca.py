"""Drive the OrcaSlicer that is installed on this PC from the command line and bring its G-code back.

Orca is AGPL-3.0, so none of its code lives in LayerWise: it runs as a separate program on the user's own
installed copy. LayerWise writes three small preset files, points Orca at an STL of the current mesh, and
reads `Metadata/plate_1.gcode` out of the 3mf Orca exports.

Things the command line insists on (found 20/10/2026 with Orca 2.4.2):
- its working folder must be writable or it exits in silence;
- a preset file needs a "type" key, and a process preset has to name a printer it is compatible with. A
  home-made machine preset has no "system name" and fails that check, so ours inherits Orca's own generic
  "MyKlipper <nozzle> nozzle" printer (vendor Custom), which every Orca install ships;
- relative extrusion needs "G92 E0" at each layer change (our machine preset sets it).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import zipfile
from dataclasses import dataclass, asdict
from pathlib import Path

import numpy as np

from layerwise.rules import PrinterProfile
from layerwise.slicer import gcode

ORCA_DOWNLOAD_URL = "https://github.com/SoftFever/OrcaSlicer/releases/latest"

INFILL_PATTERNS: list[tuple[str, str]] = [        # (label, Orca key)
    ("Gyroid", "gyroid"),
    ("Grid", "grid"),
    ("Rectilinear", "zig-zag"),
    ("Cubic", "cubic"),
    ("Crosshatch", "crosshatch"),
    ("Honeycomb", "honeycomb"),
    ("Triangles", "triangles"),
    ("Tri-hexagon", "tri-hexagon"),
    ("Lightning", "lightning"),
    ("Concentric", "concentric"),
    ("Adaptive cubic", "adaptivecubic"),
]

GENERIC_NOZZLES = (0.2, 0.4, 0.6, 0.8)             # the MyKlipper variants Orca ships


@dataclass
class PreviewSettings:
    """What the Print preview group asks for. Defaults are the 4-5-5 card's strong-part column."""
    walls: int = 4
    top_layers: int = 5
    bottom_layers: int = 5
    infill_pattern: str = "gyroid"         # Orca key
    infill_density: int = 30               # percent

    def label(self) -> str:
        name = next((lab for lab, key in INFILL_PATTERNS if key == self.infill_pattern), self.infill_pattern)
        return f"{self.walls} walls · {self.top_layers} top · {self.bottom_layers} bottom · {name.lower()} {self.infill_density}%"


@dataclass
class SliceResult:
    toolpaths: gcode.Toolpaths
    seconds: float
    orca_version: str
    settings: PreviewSettings
    profile: PrinterProfile
    gcode_path: Path


class OrcaError(RuntimeError):
    pass


class OrcaMissing(OrcaError):
    pass


# ---- finding the program ------------------------------------------------------------------------
def candidates() -> list[Path]:
    out = []
    for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        base = os.environ.get(env)
        if base:
            out.append(Path(base) / "OrcaSlicer" / "orca-slicer.exe")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        out.append(Path(local) / "Programs" / "OrcaSlicer" / "orca-slicer.exe")
    w = shutil.which("orca-slicer")
    if w:
        out.append(Path(w))
    return out


def find_orca(preferred: str | None = None) -> Path | None:
    """The orca-slicer.exe to use: the path from Settings when it exists, else the usual install spots."""
    if preferred:
        p = Path(preferred)
        if p.is_file():
            return p
    seen = set()
    for c in candidates():
        if c in seen:
            continue
        seen.add(c)
        if c.is_file():
            return c
    return None


def orca_version(exe: Path) -> str:
    """Orca's version from the resources folder next to the exe (the exe itself carries no version info)."""
    for name in ("version.txt", "resources/version.txt"):
        p = exe.parent / name
        if p.is_file():
            return p.read_text(errors="replace").strip()
    return ""


# ---- presets --------------------------------------------------------------------------------------
def _nearest_generic(nozzle: float) -> float:
    return min(GENERIC_NOZZLES, key=lambda n: abs(n - nozzle))


def write_presets(folder: Path, profile: PrinterProfile, settings: PreviewSettings,
                  bed_mm: float = 250.0, height_mm: float = 250.0) -> tuple[Path, Path, Path]:
    """Three complete preset files. The machine inherits Orca's generic Klipper printer for the nozzle size
    (that gives it the system name the compatibility check wants) and overrides what matters here. The bed is
    square, `bed_mm` a side, and `height_mm` tall: big enough for the part, never a reason to refuse it."""
    folder.mkdir(parents=True, exist_ok=True)
    nozzle = float(profile.nozzle_mm)
    parent = f"MyKlipper {_nearest_generic(nozzle):g} nozzle"
    lw = f"{profile.line_width_mm:g}"
    lh = f"{profile.layer_height_mm:g}"
    b = f"{bed_mm:g}"
    machine = {
        "type": "machine", "name": "LayerWise printer", "from": "User", "inherits": parent,
        "nozzle_diameter": [f"{nozzle:g}"],
        "printable_area": ["0x0", f"{b}x0", f"{b}x{b}", f"0x{b}"], "printable_height": f"{height_mm:g}",
        "layer_change_gcode": "G92 E0", "machine_start_gcode": "G28", "machine_end_gcode": "M104 S0",
        "max_layer_height": [f"{max(0.32, nozzle * 0.8):g}"], "min_layer_height": ["0.04"],
    }
    process = {
        "type": "process", "name": "LayerWise preview", "from": "User", "inherits": "",
        "compatible_printers": [parent, "LayerWise printer"], "compatible_printers_condition": "",
        "layer_height": lh, "initial_layer_print_height": lh,
        "line_width": lw, "initial_layer_line_width": lw, "outer_wall_line_width": lw, "inner_wall_line_width": lw,
        "top_surface_line_width": lw, "sparse_infill_line_width": lw, "internal_solid_infill_line_width": lw,
        "support_line_width": lw,
        "wall_loops": str(int(settings.walls)),
        "top_shell_layers": str(int(settings.top_layers)), "bottom_shell_layers": str(int(settings.bottom_layers)),
        "sparse_infill_pattern": settings.infill_pattern, "sparse_infill_density": f"{int(settings.infill_density)}%",
        "top_surface_pattern": "monotonicline", "bottom_surface_pattern": "monotonic",
        "enable_support": "0", "skirt_loops": "0", "brim_type": "no_brim",
        "wall_generator": "arachne", "gcode_label_objects": "0", "exclude_object": "0",
    }
    filament = {
        "type": "filament", "name": "LayerWise PLA", "from": "User", "inherits": "",
        "compatible_printers": [parent, "LayerWise printer"], "compatible_printers_condition": "",
        "filament_type": ["PLA"], "filament_diameter": ["1.75"], "filament_density": ["1.24"],
        "nozzle_temperature": ["210"], "nozzle_temperature_initial_layer": ["210"],
        "hot_plate_temp": ["60"], "hot_plate_temp_initial_layer": ["60"],
        "textured_plate_temp": ["60"], "textured_plate_temp_initial_layer": ["60"],
        "cool_plate_temp": ["60"], "cool_plate_temp_initial_layer": ["60"],
        "eng_plate_temp": ["60"], "eng_plate_temp_initial_layer": ["60"],
        "filament_max_volumetric_speed": ["12"],
    }
    paths = []
    for name, data in (("machine", machine), ("process", process), ("filament", filament)):
        p = folder / f"{name}.json"
        p.write_text(json.dumps(data, indent=1), encoding="utf-8")
        paths.append(p)
    return tuple(paths)   # type: ignore[return-value]


# ---- slicing --------------------------------------------------------------------------------------
def mesh_key(mesh, profile: PrinterProfile, settings: PreviewSettings) -> str:
    """Cache key: the exact triangles (so a rotation counts), the profile and the preview settings."""
    h = hashlib.blake2b(digest_size=16)
    h.update(np.ascontiguousarray(mesh.vertices, dtype=np.float64).tobytes())
    h.update(np.ascontiguousarray(mesh.faces, dtype=np.int64).tobytes())
    h.update(json.dumps([profile.layer_height_mm, profile.nozzle_mm, profile.line_width_mm, asdict(settings)]).encode())
    return h.hexdigest()


def work_folder() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "LayerWise" / "orca"
    base.mkdir(parents=True, exist_ok=True)
    return base


def slice_mesh(exe: Path, mesh, profile: PrinterProfile, settings: PreviewSettings,
               timeout_s: float = 180.0, log=None) -> SliceResult:
    """Export the mesh as STL, slice it with Orca, parse the G-code, and align it with the mesh.

    The part goes to Orca already centred on a bed sized to fit it, with `--arrange 0 --orient 0` so Orca
    leaves it exactly as oriented (its auto-arrange otherwise turns a part 90° about Z whenever that packs
    better, found 21/10/2026 on a real part). The toolpaths are then shifted back so they lie over the model
    where it sits in the viewport (outer-wall extents are half a line width inside the mesh's)."""
    folder = work_folder() / mesh_key(mesh, profile, settings)[:16]
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.log"):
        try:
            old.unlink()
        except OSError:
            pass
    lo, hi = mesh.bounds
    size = hi - lo
    bed = float(max(250.0, np.ceil(max(size[0], size[1])) + 40.0))
    height = float(max(250.0, np.ceil(size[2]) + 20.0))
    placed = mesh.copy()
    placed.apply_translation([bed / 2 - (lo[0] + hi[0]) / 2, bed / 2 - (lo[1] + hi[1]) / 2, -lo[2]])
    stl = folder / "model.stl"
    placed.export(str(stl))
    machine, process, filament = write_presets(folder, profile, settings, bed_mm=bed, height_mm=height)
    out = folder / "out.3mf"
    if out.exists():
        out.unlink()
    cmd = [str(exe), "--load-settings", f"{machine};{process}", "--load-filaments", str(filament),
           "--arrange", "0", "--orient", "0", "--slice", "0", "--export-3mf", out.name, str(stl)]
    t0 = time.perf_counter()
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(cmd, cwd=str(folder), capture_output=True, text=True, timeout=timeout_s, **kwargs)
    except subprocess.TimeoutExpired as exc:
        raise OrcaError(f"The slicing engine took longer than {timeout_s:.0f} s and was stopped.") from exc
    except OSError as exc:
        raise OrcaError(f"Could not start the slicing engine:\n{exc}") from exc
    seconds = time.perf_counter() - t0
    if log is not None:
        log(f"orca exit {r.returncode} in {seconds:.1f}s")
    if not out.exists():
        tail = _log_tail(folder, r)
        raise OrcaError("The slicing engine did not produce a slice.\n\nIt said:\n" + tail)
    with zipfile.ZipFile(out) as z:
        names = [n for n in z.namelist() if n.startswith("Metadata/plate_") and n.endswith(".gcode")]
        if not names:
            raise OrcaError("The slicing engine's output has no G-code in it.")
        text = z.read(sorted(names)[0]).decode("utf-8", "replace")
    gpath = folder / "plate_1.gcode"
    gpath.write_text(text, encoding="utf-8")
    tp = gcode.parse(text)
    if len(tp) == 0:
        raise OrcaError("The G-code has no extrusion moves to show.")
    _align(tp, mesh, profile)
    return SliceResult(toolpaths=tp, seconds=seconds, orca_version=tp.generator or orca_version(exe),
                       settings=settings, profile=profile, gcode_path=gpath)


def _align(tp: gcode.Toolpaths, mesh, profile: PrinterProfile) -> None:
    """Shift the toolpaths so the outer walls sit on the mesh: XY by bounding-box centres, Z so the first
    layer's top is one layer height above the model's floor."""
    try:
        i = tp.features.index("Outer wall")
        sel = tp.feature == i
    except ValueError:
        sel = np.ones(len(tp), dtype=bool)
    if not sel.any():
        return
    pts = np.concatenate([tp.start[sel], tp.end[sel]])
    g_lo, g_hi = pts.min(axis=0), pts.max(axis=0)
    m_lo, m_hi = mesh.bounds
    dx = (m_lo[0] + m_hi[0]) / 2 - (g_lo[0] + g_hi[0]) / 2
    dy = (m_lo[1] + m_hi[1]) / 2 - (g_lo[1] + g_hi[1]) / 2
    dz = float(m_lo[2]) - 0.0
    tp.shift(float(dx), float(dy), dz)


def _log_tail(folder: Path, r: subprocess.CompletedProcess) -> str:
    parts = []
    err = (r.stderr or "").strip()
    if err:
        parts.append(err.splitlines()[-1])
    for lg in sorted(folder.glob("*.log")):
        lines = lg.read_text(errors="replace").splitlines()
        parts.extend(l for l in lines[-4:] if "OpenGL" not in l and "GLFW" not in l and "thumbnail" not in l)
    return "\n".join(parts[-5:]) or f"exit code {r.returncode}"
