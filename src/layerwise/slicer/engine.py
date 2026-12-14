"""Drive the slicing engine that ships inside LayerWise from the command line and bring its G-code back.

The engine is OrcaSlicer's command-line program, carried in the `engine\\` folder of the installation (the
bundle is made by `tools\\make_engine.py` from an installed copy, and `layerwise.spec` packs it). Orca is
AGPL-3.0, so none of its code lives in LayerWise: it runs as a separate program, its licence and a notice sit
beside it in that folder, and nothing the user sees names it. Bundling it means every PC slices with the same
engine version this code was tested against (a friend's PC with an older install crashed its command line
with an access violation, 22/10/2026: older releases had a known CLI segfault on --slice / --export-3mf).

LayerWise writes three small preset files, points the engine at an STL of the current mesh, and reads
`Metadata/plate_1.gcode` out of the 3mf it exports.

Things the command line insists on (found 20/10/2026 with version 2.4.2):
- its working folder must be writable or it exits in silence;
- a preset file needs a "type" key, and a process preset has to name a printer it is compatible with. A
  home-made machine preset has no "system name" and fails that check, so ours inherits the engine's own generic
  "MyKlipper <nozzle> nozzle" printer (vendor Custom, in resources/profiles), which the bundle carries;
- relative extrusion needs "G92 E0" at each layer change (our machine preset sets it);
- `--debug 4` makes it log every stage to `00000.log` in the working folder, so a crash leaves a trail.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass, asdict
from pathlib import Path

import numpy as np

from layerwise.rules import PrinterProfile
from layerwise.slicer import gcode

ENGINE_EXE = "orca-slicer.exe"
ENGINE_FOLDER = "engine"
DEBUG_LEVEL = "4"                                  # 0 fatal .. 5 trace; 4 logs every stage, ~400 lines a slice

INFILL_PATTERNS: list[tuple[str, str]] = [        # (label, engine key)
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

GENERIC_NOZZLES = (0.2, 0.4, 0.6, 0.8)             # the MyKlipper variants the engine ships


@dataclass
class PreviewSettings:
    """What the Print preview group asks for. Defaults are the 4-5-5 card's strong-part column."""
    walls: int = 4
    top_layers: int = 5
    bottom_layers: int = 5
    infill_pattern: str = "gyroid"         # engine key
    infill_density: int = 30               # percent

    def label(self) -> str:
        name = next((lab for lab, key in INFILL_PATTERNS if key == self.infill_pattern), self.infill_pattern)
        return f"{self.walls} walls · {self.top_layers} top · {self.bottom_layers} bottom · {name.lower()} {self.infill_density}%"


@dataclass
class SliceResult:
    toolpaths: gcode.Toolpaths
    seconds: float
    engine_version: str
    settings: PreviewSettings
    profile: PrinterProfile
    gcode_path: Path
    note: str = ""                    # something the user should know about how this was sliced (see slice_mesh)


class EngineError(RuntimeError):
    """The slice failed. `details` carries the engine's log tail for the Show details button."""

    def __init__(self, message: str, details: str = "") -> None:
        super().__init__(message)
        self.details = details


class EngineMissing(EngineError):
    pass


# ---- finding the program ------------------------------------------------------------------------
def bundled_engine() -> Path:
    """Where the shipped engine lives: `_internal\\engine\\` in the frozen app, `engine\\` in the repo."""
    if getattr(sys, "frozen", False):
        root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        root = Path(__file__).resolve().parents[3]
    return root / ENGINE_FOLDER / ENGINE_EXE


def installed_candidates() -> list[Path]:
    """Copies installed on this PC, a fallback for the developer's checkout before make_engine.py has run."""
    out = []
    for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        base = os.environ.get(env)
        if base:
            out.append(Path(base) / "OrcaSlicer" / ENGINE_EXE)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        out.append(Path(local) / "Programs" / "OrcaSlicer" / ENGINE_EXE)
    w = shutil.which(ENGINE_EXE)
    if w:
        out.append(Path(w))
    return out


def find_engine() -> Path | None:
    """The engine to use: the bundled one; in a checkout without the bundle, an installed copy."""
    exe = bundled_engine()
    if exe.is_file():
        return exe
    if getattr(sys, "frozen", False):
        return None
    seen = set()
    for c in installed_candidates():
        if c in seen:
            continue
        seen.add(c)
        if c.is_file():
            return c
    return None


def engine_version(exe: Path) -> str:
    """The version make_engine.py recorded beside the bundle (the exe itself carries no version info)."""
    p = exe.parent / "VERSION.txt"
    if p.is_file():
        return p.read_text(errors="replace").strip()
    return ""


# ---- presets --------------------------------------------------------------------------------------
def _nearest_generic(nozzle: float) -> float:
    return min(GENERIC_NOZZLES, key=lambda n: abs(n - nozzle))


NO_FIRST_LAYER_MM2 = 2.0      # a part with less than this in its first layer has no first layer to print


def first_layer_area(mesh, layer_mm: float) -> float | None:
    """How much of the part there is in its first layer: the area of the cut half a layer above its lowest point,
    in mm² (None when that cannot be worked out).

    A part standing on a point or an edge of a curved skin has next to nothing there, and the engine then
    refuses the whole part with one word, "Errors" (Paul's second trim, 14/12/2026: 0.3 mm² on the plate; it
    looked like the custom supports he had just added had broken the slicing)."""
    try:
        z0 = float(mesh.bounds[0][2]) + 0.5 * float(layer_mm)
        cut = mesh.section(plane_origin=[0.0, 0.0, z0], plane_normal=[0.0, 0.0, 1.0])
        if cut is None:
            return 0.0
        flat = (cut.to_2D if hasattr(cut, "to_2D") else cut.to_planar)()[0]
        return float(sum(p.area for p in flat.polygons_full))
    except Exception:
        return None


def write_presets(folder: Path, profile: PrinterProfile, settings: PreviewSettings,
                  bed_mm: float = 250.0, height_mm: float = 250.0, supports: bool = False) -> tuple[Path, Path, Path]:
    """Three complete preset files. The machine inherits the engine's generic Klipper printer for the nozzle
    size (that gives it the system name the compatibility check wants) and overrides what matters here. The
    bed is square, `bed_mm` a side, and `height_mm` tall: big enough for the part, never a reason to refuse it."""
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
        "enable_support": "1" if supports else "0", "skirt_loops": "0", "brim_type": "no_brim",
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
    base = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "LayerWise" / "slicer"
    base.mkdir(parents=True, exist_ok=True)
    return base


def slice_mesh(exe: Path, mesh, profile: PrinterProfile, settings: PreviewSettings,
               timeout_s: float = 180.0, log=None) -> SliceResult:
    """Export the mesh as STL, slice it with the engine, parse the G-code, and align it with the mesh.

    The part goes to the engine already centred on a bed sized to fit it, with `--arrange 0 --orient 0` so it
    is left exactly as oriented (its auto-arrange otherwise turns a part 90° about Z whenever that packs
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
    out = folder / "out.3mf"
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    def run(supports: bool):
        machine, process, filament = write_presets(folder, profile, settings, bed_mm=bed, height_mm=height,
                                                   supports=supports)
        if out.exists():
            out.unlink()
        cmd = [str(exe), "--debug", DEBUG_LEVEL, "--load-settings", f"{machine};{process}", "--load-filaments",
               str(filament), "--arrange", "0", "--orient", "0", "--slice", "0", "--export-3mf", out.name, str(stl)]
        try:
            return subprocess.run(cmd, cwd=str(folder), capture_output=True, text=True, timeout=timeout_s, **kwargs)
        except subprocess.TimeoutExpired as exc:
            raise EngineError(f"The slicing engine took longer than {timeout_s:.0f} s and was stopped.",
                              _details(exe, folder, None)) from exc
        except OSError as exc:
            raise EngineError(f"Could not start the slicing engine:\n{exc}", _details(exe, folder, None)) from exc

    # The preview is sliced with the slicer's own supports OFF: what it shows is the part as designed. A part
    # with no first layer of its own cannot be sliced that way at all (the engine stops with "Errors"), so that
    # one is sliced with them on, and the result says so. Any other refusal gets the same second try before it
    # is reported.
    t0 = time.perf_counter()
    contact = first_layer_area(placed, profile.layer_height_mm)
    note = ""
    supports = contact is not None and contact < NO_FIRST_LAYER_MM2
    r = run(supports)
    if not out.exists() and not supports:
        first = r
        r = run(True)
        if not out.exists():
            raise EngineError(_failure_text(first), _details(exe, folder, first))
        supports = True
    seconds = time.perf_counter() - t0
    if log is not None:
        log(f"engine exit {r.returncode} in {seconds:.1f}s")
    if not out.exists():
        text = _failure_text(r)
        if contact is not None and contact < NO_FIRST_LAYER_MM2:
            text = (f"The part touches the build plate on only {contact:.1f} mm², so there is no first layer to print, "
                    "and the slicing engine could not slice it even with supports. Lay a flatter face down "
                    "(Orientation > Lay on face), or give the part a flat bottom.\n\n" + text)
        raise EngineError(text, _details(exe, folder, r))
    if supports:
        if contact is not None and contact < NO_FIRST_LAYER_MM2:
            note = (f"This part touches the build plate on only {contact:.1f} mm², so it has no first layer of its own "
                    "and cannot be printed as it stands. The preview was sliced with the slicer's supports switched "
                    "on so there is something to show. Lay a flatter face down (Orientation > Lay on face), or "
                    "give the part a flat bottom.")
        else:
            note = ("The slicing engine refused this part without supports (a layer with nothing under it that it "
                    "could not start in the air), so the preview was sliced with the slicer's supports switched on.")
    with zipfile.ZipFile(out) as z:
        names = [n for n in z.namelist() if n.startswith("Metadata/plate_") and n.endswith(".gcode")]
        if not names:
            raise EngineError("The slicing engine's output has no G-code in it.", _details(exe, folder, r))
        text = z.read(sorted(names)[0]).decode("utf-8", "replace")
    gpath = folder / "plate_1.gcode"
    gpath.write_text(text, encoding="utf-8")
    tp = gcode.parse(text)
    if len(tp) == 0:
        raise EngineError("The G-code has no extrusion moves to show.", _details(exe, folder, r))
    _align(tp, mesh, profile)
    return SliceResult(toolpaths=tp, seconds=seconds, engine_version=engine_version(exe) or tp.generator,
                       settings=settings, profile=profile, gcode_path=gpath, note=note)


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


_NOISE = ("OpenGL", "GLFW", "thumbnail")           # the engine tries to render a thumbnail; failing that is normal


def _failure_text(r: subprocess.CompletedProcess) -> str:
    """One readable sentence about why the engine produced nothing."""
    code = r.returncode
    if code is not None and code < 0:
        code += 2 ** 32
    if code == 0xC0000005:
        why = "The slicing engine crashed (access violation)"
    elif code == 0xC000007B:
        why = "The slicing engine could not start (a program file is damaged or missing)"
    elif code:
        why = f"The slicing engine stopped with exit code {code} (0x{code:08X})"
    else:
        why = "The slicing engine finished without writing a slice"
    err = (r.stderr or "").strip().splitlines()
    tail = [l for l in err if not any(n in l for n in _NOISE)]
    text = why + "."
    if tail:
        text += "\n\nIt said:\n" + tail[-1]
    return text + "\n\nClick Show details for the engine's log, and send it to paul.sharman@cdg.uk.com if it keeps happening."


def _details(exe: Path, folder: Path, r: subprocess.CompletedProcess | None) -> str:
    """Everything a bug report needs: engine, folder, exit code, stderr and the log's last 60 lines."""
    lines = [f"Engine: {exe}", f"Engine version: {engine_version(exe) or 'unknown'}", f"Work folder: {folder}"]
    if r is not None:
        lines.append(f"Exit code: {r.returncode}")
        err = (r.stderr or "").strip()
        if err:
            lines += ["", "stderr:", err[-2000:]]
    for lg in sorted(folder.glob("*.log")):
        try:
            text = lg.read_text(errors="replace").splitlines()
        except OSError:
            continue
        lines += ["", f"{lg.name} (last {min(60, len(text))} of {len(text)} lines):"] + text[-60:]
    return "\n".join(lines)
