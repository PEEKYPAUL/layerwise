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
  dfam_test_bracket.step  Scan and fix: a mounting bracket with three horizontal holes through the wall (Ø5, Ø8,
                          Ø12), a blind Ø6 horizontal hole in a boss, two counterbores from below, one from
                          above, a shelf that overhangs and a filleted inner corner (written through OpenCascade)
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


def bracket_step(path: Path) -> None:
    """A mounting bracket for Scan and fix: enough real features for six hole targets of both kinds.

    Base plate 120 x 60 x 10 with a 50 mm back wall along y = 50..60, a 30 x 20 x 25 boss on the plate, a 30 x 15 x 5
    shelf sticking out of the wall (a 15 mm cantilever for checks 02 and 08), the plate/wall inner corner filleted
    R4 (check 03 lists it, nothing under it). Holes: Ø5, Ø12 and Ø8 through the wall along Y (check 06: amber,
    red, amber); a blind Ø6 along X into the boss (amber, and the wizard must stop its tool at the blind end);
    Ø5 and Ø6.5 through the plate with Ø10 x 4 and Ø11 x 5 counterbores from BELOW (check 07, floating); Ø4 with
    a Ø8 x 3 counterbore from ABOVE (listed OK, not floating).
    """
    from OCP.Bnd import Bnd_Box
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    def box(x0, y0, z0, dx, dy, dz):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), dx, dy, dz).Shape()

    def cyl(r, p, d, h):
        return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*p), gp_Dir(*d)), r, h).Shape()

    shape = box(0, 0, 0, 120, 60, 10)                                    # plate
    for tool in (box(0, 50, 0, 120, 10, 50),                             # back wall
                 box(10, 10, 10, 30, 20, 25),                            # boss
                 box(70, 35, 35, 30, 15, 5)):                            # shelf out of the wall face (y 35..50)
        shape = BRepAlgoAPI_Fuse(shape, tool).Shape()

    # Fillet the inner corner where the wall meets the plate top: the edge along X at y = 50, z = 10
    def static(cls, name):          # OCP builds expose statics as Name_s or Name
        return getattr(cls, name + "_s", None) or getattr(cls, name)

    fillet = BRepFilletAPI_MakeFillet(shape)
    explorer = TopExp_Explorer(shape, TopAbs_EDGE)
    added = 0
    while explorer.More():
        edge = static(TopoDS, "Edge")(explorer.Current())
        explorer.Next()
        bb = Bnd_Box()
        static(BRepBndLib, "Add")(edge, bb, False)
        lo, hi = bb.CornerMin(), bb.CornerMax()
        if abs(lo.Y() - 50) < 0.01 and abs(hi.Y() - 50) < 0.01 and abs(lo.Z() - 10) < 0.01 and abs(hi.Z() - 10) < 0.01 \
                and hi.X() - lo.X() > 100:
            fillet.Add(4.0, edge)
            added += 1
    if added:
        shape = fillet.Shape()

    for tool in (cyl(2.5, (20, -1, 30), (0, 1, 0), 62),                 # Ø5 through the wall
                 cyl(6.0, (60, -1, 30), (0, 1, 0), 62),                 # Ø12 through the wall
                 cyl(4.0, (100, -1, 30), (0, 1, 0), 62),                # Ø8 through the wall
                 cyl(3.0, (9, 20, 22.5), (1, 0, 0), 16),                # Ø6 blind, 15 deep into the boss from x = 10
                 cyl(2.5, (60, 25, -1), (0, 0, 1), 12), cyl(5.0, (60, 25, -1), (0, 0, 1), 5),      # Ø5 + Ø10 x 4 from below
                 cyl(3.25, (90, 25, -1), (0, 0, 1), 12), cyl(5.5, (90, 25, -1), (0, 0, 1), 6),     # Ø6.5 + Ø11 x 5 from below
                 cyl(2.0, (105, 20, -1), (0, 0, 1), 12), cyl(4.0, (105, 20, 7), (0, 0, 1), 4)):    # Ø4 + Ø8 x 3 from above
        shape = BRepAlgoAPI_Cut(shape, tool).Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def fillet_step(path: Path) -> None:
    """The fillet part as a solid: a 20 mm column under a 40 mm slab, an R8 concave fillet under the right wing
    (check 03 FAIL: it runs to horizontal under the overhang), an 8 mm 45° chamfer under the left wing (fine).
    Scan and fix phase 2 removes the fillet and chamfers, re-fillets or leaves the recovered edge."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    def static(cls, name):
        return getattr(cls, name + "_s", None) or getattr(cls, name)

    def edges_at(shape, x, z):
        """Edges running along Y at the given x, z (the concave corners under the slab)."""
        out = []
        ex = TopExp_Explorer(shape, TopAbs_EDGE)
        while ex.More():
            e = static(TopoDS, "Edge")(ex.Current())
            ex.Next()
            bb = Bnd_Box()
            static(BRepBndLib, "Add")(e, bb, False)
            lo, hi = bb.CornerMin(), bb.CornerMax()
            if abs(lo.X() - x) < 0.01 and abs(hi.X() - x) < 0.01 and abs(lo.Z() - z) < 0.01 and abs(hi.Z() - z) < 0.01 \
                    and hi.Y() - lo.Y() > 20:
                out.append(e)
        return out

    # 9 mm wings over an 8 mm fillet / chamfer: a 1 mm lip stays flat either side (check 02 lists it as a short lip)
    column = BRepPrimAPI_MakeBox(gp_Pnt(20, 0, 0), 20, 30, 30).Shape()
    slab = BRepPrimAPI_MakeBox(gp_Pnt(11, 0, 30), 38, 30, 10).Shape()
    shape = BRepAlgoAPI_Fuse(column, slab).Shape()
    mk = BRepFilletAPI_MakeFillet(shape)
    for e in edges_at(shape, 40, 30):
        mk.Add(8.0, e)
    shape = mk.Shape()
    ch = BRepFilletAPI_MakeChamfer(shape)
    for e in edges_at(shape, 20, 30):
        ch.Add(8.0, e)
    shape = ch.Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def draft_step(path: Path) -> None:
    """The draft part as a solid: a 40 mm cube whose four side walls lean in 2° (check 05 flags all four), made
    with the kernel's own draft-angle operation from a neutral plane at the base. Scan and fix phase 3 straightens
    each wall through its top edge or its bottom edge with the same operation."""
    from OCP.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    import math

    def static(cls, name):
        return getattr(cls, name + "_s", None) or getattr(cls, name)

    box = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 40, 40, 40).Shape()
    op = BRepOffsetAPI_DraftAngle(box)
    up = gp_Dir(0, 0, 1)
    neutral = gp_Pln(gp_Pnt(0, 0, 0), up)
    ex = TopExp_Explorer(box, TopAbs_FACE)
    while ex.More():
        f = static(TopoDS, "Face")(ex.Current())
        ex.Next()
        n = BRepAdaptor_Surface(f).Plane().Axis().Direction()
        if abs(n.Z()) < 0.5:                       # the four side walls
            op.Add(f, up, math.radians(2.0), neutral, True)
    op.Build()
    shape = op.Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def main() -> None:
    for name, fn in (("bracket", bracket), ("bridge", bridge), ("fillet", fillet), ("draft", draft),
                     ("holes", holes), ("thin", thin), ("everything", everything)):
        m = fn()
        out = HERE / f"dfam_test_{name}.stl"
        m.export(out)
        print(f"wrote {out.name:24s} watertight={m.is_watertight!s:5s} extents={np.round(m.extents, 2)} faces={len(m.faces)}")
    for name, fn in (("holes", holes_step), ("bracket", bracket_step), ("fillet", fillet_step), ("draft", draft_step)):
        step = HERE / f"dfam_test_{name}.step"
        fn(step)
        print(f"wrote {step.name:24s} {step.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
