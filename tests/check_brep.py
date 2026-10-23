"""Headless check of the B-rep path: the solid kept after a STEP load, edited, re-checked and written out.

Loads tests/models/dfam_test_holes.step (make_test_models.py writes it), then:
  1. the loaded model carries a valid solid whose faces line up with the FaceInfo table;
  2. rotating the model moves the solid with the mesh (bounds agree);
  3. cutting a new hole through the solid and rebuilding the model changes what rule 06 sees;
  4. the edited solid is written to STEP, re-opened through load_model, and the checks read the same.

Run:  python tests/check_brep.py
Exits non-zero on the first failed expectation.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from layerwise.model import load_model                                  # noqa: E402
from layerwise.model.step_loader import _ocp, brep_faces               # noqa: E402
from layerwise.rules import ALL_RULES, PrinterProfile                   # noqa: E402

MODELS = Path(__file__).resolve().parent / "models"
SOURCE = MODELS / "dfam_test_holes.step"
EXPORT = MODELS / "dfam_test_holes_cut.step"      # git-ignored like every generated model


def expect(cond: bool, what: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        sys.exit(1)


def shape_bounds(shape) -> np.ndarray:
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    box = Bnd_Box()
    (getattr(BRepBndLib, "Add_s", None) or BRepBndLib.Add)(shape, box, False)
    lo = box.CornerMin()
    hi = box.CornerMax()
    return np.array([[lo.X(), lo.Y(), lo.Z()], [hi.X(), hi.Y(), hi.Z()]])


def run_rules(model, profile):
    out = {}
    for rule in ALL_RULES:
        if rule.implemented:
            r = rule.run(model, profile)
            out[rule.id] = (r.worst.name, r.summary)
    return out


def main() -> None:
    if not SOURCE.exists():
        sys.exit(f"{SOURCE.name} missing: run tests/models/make_test_models.py first")
    profile = PrinterProfile(layer_height_mm=0.2)
    o = _ocp()

    print(f"== {SOURCE.name}")
    t0 = time.perf_counter()
    m = load_model(SOURCE)
    print(f"  loaded in {time.perf_counter() - t0:.2f}s: {m.describe().replace(chr(10), '  |  ')}")
    expect(m.shape is not None, "solid kept on the model")
    valid, n_solids = m.validate_shape()
    expect(valid and n_solids == 1, f"solid valid, {n_solids} solid")
    faces = brep_faces(m.shape)
    expect(len(faces) == 1 + max(m.faces), f"{len(faces)} B-rep faces line up with the FaceInfo indices")
    expect(m.brep_face(0) is not None, "brep_face(0) answers")
    expect(len(m.face_ids) == m.triangle_count, "one face id per triangle after clean-up")
    sb, mb = shape_bounds(m.shape), m.bounds
    expect(np.allclose(sb, mb, atol=0.15), f"solid and mesh share a frame (z from {sb[0, 2]:.2f} to {sb[1, 2]:.2f})")
    before = run_rules(m, profile)
    for rid, (worst, summary) in before.items():
        print(f"    [{rid}] {worst:4s} {summary}")

    print("== rotate 90 degrees about X")
    rot = np.eye(4)
    rot[:3, :3] = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]
    m.transform(rot)
    expect(m.shape is not None, "solid survived the transform")
    sb, mb = shape_bounds(m.shape), m.bounds
    expect(np.allclose(sb, mb, atol=0.15), f"solid followed the mesh ({mb[1] - mb[0]} mm)")
    expect(abs(sb[0, 2]) < 0.15, "solid sits on the plate")
    m.transform(np.linalg.inv(rot))

    print("== cut a new vertical hole through the solid")
    BRepPrimAPI_MakeCylinder = __import__("OCP.BRepPrimAPI", fromlist=["x"]).BRepPrimAPI_MakeCylinder
    BRepAlgoAPI_Cut = __import__("OCP.BRepAlgoAPI", fromlist=["x"]).BRepAlgoAPI_Cut
    gp = __import__("OCP.gp", fromlist=["x"])
    lo, hi = m.bounds
    # Clear of the horizontal hole (x 25 to 35) and both counterbores (x 6 to 18 and 42 to 54), so the
    # new cylinder meets nothing and stays one face.
    cx, cy = 22.0, 10.0
    tool = BRepPrimAPI_MakeCylinder(gp.gp_Ax2(gp.gp_Pnt(cx, cy, lo[2] - 1.0), gp.gp_Dir(0, 0, 1)), 3.0,
                                    float(hi[2] - lo[2]) + 2.0).Shape()
    cut = BRepAlgoAPI_Cut(m.shape, tool).Shape()
    m2 = m.rebuild_from_shape(cut, "a new 6 mm vertical hole cut by check_brep.py")
    valid, n_solids = m2.validate_shape()
    expect(valid and n_solids == 1, "edited solid valid")
    expect(len(m2.faces) == len(m.faces) + 1, f"one more face ({len(m2.faces)}) after the cut")
    expect(m2.path == m.path and m2.kind == "brep", "rebuilt model keeps the path and kind")
    after = run_rules(m2, profile)
    for rid, (worst, summary) in after.items():
        print(f"    [{rid}] {worst:4s} {summary}")
    expect(after["06"] != before["06"], "rule 06 sees the new hole")

    print(f"== write {EXPORT.name} and read it back")
    m2.export_step(EXPORT)
    expect(EXPORT.exists() and EXPORT.stat().st_size > 1000, f"{EXPORT.stat().st_size:,} bytes written")
    m3 = load_model(EXPORT)
    valid, n_solids = m3.validate_shape()
    expect(valid and n_solids == 1, "re-opened solid valid")
    expect(len(m3.faces) == len(m2.faces), f"same face count ({len(m3.faces)}) after the round trip")
    expect(np.allclose(m3.bounds, m2.bounds, atol=0.15), "same bounds after the round trip")
    again = run_rules(m3, profile)
    same = [rid for rid in after if after[rid] == again[rid]]
    diff = [rid for rid in after if after[rid] != again[rid]]
    for rid in diff:
        print(f"    [{rid}] before export: {after[rid]}   after: {again[rid]}")
    expect(not diff, f"every check reads the same after the round trip ({len(same)} checks)")
    print("all good")


if __name__ == "__main__":
    main()
