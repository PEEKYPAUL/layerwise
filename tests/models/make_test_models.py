"""Build the test models used to exercise the rules. Run: python tests/models/make_test_models.py

Each model targets one rule (all of them are valid, watertight parts):
  dfam_test_bracket.stl   rule 01: 45 deg chamfer (green at 0.2), 65 deg overhang (red), 40 mm cantilever ceiling
  dfam_test_bridge.stl    rule 02: a 40 mm bridge anchored both ends (amber at the default limits)
  dfam_test_fillet.stl    rule 03: concave fillet under a slab on one side, a 45 deg chamfer on the other
  dfam_test_draft.stl     rule 05: a block with 2 degree drafted walls
  dfam_test_holes.stl     rules 06/07: horizontal hole, vertical hole with a counterbore from below, one from above
  dfam_test_holes.step    the same part written through OpenCascade (exercises the STEP path)
  dfam_test_thin.stl      rule 10: a box with 0.6 / 1.2 / 2.0 / 3.0 mm walls
  dfam_test_everything.stl  every check at once (hover tips, reports): overhang, cantilever + fillet, draft, holes, fin
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh
from shapely.geometry import Polygon

HERE = Path(__file__).resolve().parent


def _profile_prism(pts, depth: float) -> trimesh.Trimesh:
    """Extrude a 2D (x, z) profile along +Y by `depth` and sit it on Z = 0."""
    poly = Polygon(pts)
    assert poly.is_valid, "invalid polygon"
    mesh = trimesh.creation.extrude_polygon(poly, height=depth)
    mesh.apply_transform(trimesh.transformations.rotation_matrix(np.radians(90), [1, 0, 0]))
    mesh.apply_translation([0, 0, -mesh.bounds[0][2]])
    return mesh


def _box(x0, x1, y0, y1, z0, z1) -> trimesh.Trimesh:
    b = trimesh.creation.box((x1 - x0, y1 - y0, z1 - z0))
    b.apply_translation([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2])
    return b


def _cyl(radius, p0, p1, sections=96) -> trimesh.Trimesh:
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    h = float(np.linalg.norm(p1 - p0))
    c = trimesh.creation.cylinder(radius=radius, height=h, sections=sections)
    T = trimesh.geometry.align_vectors([0, 0, 1], (p1 - p0) / h)
    c.apply_transform(T)
    c.apply_translation((p0 + p1) / 2)
    return c


def _cut(base: trimesh.Trimesh, *tools: trimesh.Trimesh) -> trimesh.Trimesh:
    out = trimesh.boolean.difference([base, *tools], engine="manifold")
    out.merge_vertices()
    return out


def bracket() -> trimesh.Trimesh:
    dx65 = 10 * np.tan(np.radians(65))
    pts = [(20, 0), (60, 0), (60, 10), (60 + dx65, 20), (60 + dx65, 40), (-30, 40), (-30, 34), (10, 34), (10, 30), (20, 20)]
    return _profile_prism(pts, 30.0)


def bridge() -> trimesh.Trimesh:
    # 60 x 20 x 30 block with the bottom middle removed: two 10 mm columns and a beam with a 40 mm ceiling at Z 20
    return _cut(_box(0, 60, 0, 20, 0, 30), _box(10, 50, -1, 21, -1, 20))


def fillet() -> trimesh.Trimesh:
    # column x 20..40, slab z 30..40 from x 10..50; concave R10 fillet on the right, 45 deg chamfer on the left
    arc = [(50 + 10 * np.cos(t), 20 + 10 * np.sin(t)) for t in np.linspace(np.pi, np.pi / 2, 16)]
    pts = [(20, 0), (40, 0), (40, 20), *arc, (50, 40), (10, 40), (10, 30), (20, 20)]
    return _profile_prism(pts, 30.0)


def draft() -> trimesh.Trimesh:
    # 40 x 40 base tapering 2 degrees per side over 40 mm height
    d = 40 * np.tan(np.radians(2))
    lo = [(0, 0, 0), (40, 0, 0), (40, 40, 0), (0, 40, 0)]
    hi = [(d, d, 40), (40 - d, d, 40), (40 - d, 40 - d, 40), (d, 40 - d, 40)]
    m = trimesh.convex.convex_hull(np.array(lo + hi, dtype=float))
    return m


def holes() -> trimesh.Trimesh:
    base = _box(0, 60, 0, 40, 0, 30)
    hole_h = _cyl(5.0, (30, -1, 15), (30, 41, 15))             # horizontal, dia 10, along Y
    hole_v1 = _cyl(3.0, (12, 20, -1), (12, 20, 31))             # vertical through, dia 6
    cbore_lo = _cyl(6.0, (12, 20, -1), (12, 20, 6))             # counterbore from BELOW, 6 deep -> ceiling ring at Z 6
    hole_v2 = _cyl(3.0, (48, 20, -1), (48, 20, 31))             # vertical through, dia 6
    cbore_hi = _cyl(6.0, (48, 20, 24), (48, 20, 31))            # counterbore from ABOVE (control, prints fine)
    return _cut(base, hole_h, hole_v1, cbore_lo, hole_v2, cbore_hi)


def holes_step(path: Path) -> None:
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def cyl(r, p, d, h):
        return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*p), gp_Dir(*d)), r, h).Shape()

    shape = BRepPrimAPI_MakeBox(60.0, 40.0, 30.0).Shape()
    for tool in (cyl(5.0, (30, -1, 15), (0, 1, 0), 42),
                 cyl(3.0, (12, 20, -1), (0, 0, 1), 32), cyl(6.0, (12, 20, -1), (0, 0, 1), 7),
                 cyl(3.0, (48, 20, -1), (0, 0, 1), 32), cyl(6.0, (48, 20, 24), (0, 0, 1), 7)):
        shape = BRepAlgoAPI_Cut(shape, tool).Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def thin() -> trimesh.Trimesh:
    # open-top box: walls 0.6 (left), 2.0 (right), 1.2 (front), 3.0 (back), floor 1.0
    return _cut(_box(0, 40, 0, 40, 0, 30), _box(0.6, 38.0, 1.2, 37.0, 1.0, 31.0))


def everything() -> trimesh.Trimesh:
    """One part that trips every check (for trying the hover tips and the reports, Paul 22/10/2026):
    a 65 deg overhang on the right (01 red), a 22 mm cantilever slab (02 red) with an R8 fillet where it
    meets the column (03 red), a 3 deg drafted left wall (05 amber), a horizontal dia 10 hole (06 red), a
    vertical dia 6 hole with a counterbore from below (07 red), the supports those need (08 red), an
    orientation worth changing (09 amber) and a 0.8 mm fin on top (10 red). 04 is advisory on every part."""
    dx65 = 10 * np.tan(np.radians(65))
    d3 = 10 * np.tan(np.radians(3))
    arc = [(32 + 8 * np.cos(t), 18 + 8 * np.sin(t)) for t in np.linspace(np.pi / 2, 0, 12)]
    pts = [(0, 0), (90, 0), (90, 10), (90 + dx65, 20), (90 + dx65, 30), (10, 30), (10, 26),
           (32, 26), *arc, (40, 18), (40, 10), (d3, 10)]
    body = _profile_prism(pts, 40.0)
    body.apply_translation([0, -body.bounds[0][1], 0])          # the extrusion lands at Y 0..40
    fin = _box(60, 60.8, 6, 34, 29, 42)
    body = trimesh.boolean.union([body, fin], engine="manifold")
    hole_h = _cyl(5.0, (70, -1, 15), (70, 41, 15))
    hole_v = _cyl(3.0, (50, 20, -1), (50, 20, 31))
    cbore = _cyl(6.0, (50, 20, -1), (50, 20, 6))
    return _cut(body, hole_h, hole_v, cbore)


def main() -> None:
    for name, fn in (("bracket", bracket), ("bridge", bridge), ("fillet", fillet), ("draft", draft),
                     ("holes", holes), ("thin", thin), ("everything", everything)):
        m = fn()
        out = HERE / f"dfam_test_{name}.stl"
        m.export(out)
        print(f"wrote {out.name:24s} watertight={m.is_watertight!s:5s} extents={np.round(m.extents, 2)} faces={len(m.faces)}")
    step = HERE / "dfam_test_holes.step"
    holes_step(step)
    print(f"wrote {step.name:24s} {step.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
