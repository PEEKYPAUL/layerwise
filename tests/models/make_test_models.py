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
  dfam_test_boss.step     Scan and fix on a round boss on its side: a wall with a Ø16 boss sticking out horizontally,
                          a Ø6 hole through it (written through OpenCascade)
  dfam_test_draft_complex.step  Scan and fix on check 05: drafted bosses, pocket and rib whose walls meet convex
                          corner and top fillets, a top chamfer and concave base fillets (written through OpenCascade)
  dfam_test_bellmouth.step  Scan and fix on a flared lip: a 1.5 mm revolved shell shaped like a cowl inlet, whose
                          outer skin leaves the flat lip almost horizontal (written through OpenCascade)
  dfam_test_slot.step     Scan and fix on slots: a wall with a sideways and an upright obround slot through it (check
                          06, not check 03) and a boss hanging under a shelf with an R2 ring fillet at its root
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


def draft_complex_step(path: Path) -> None:
    """The complex drafted part for Scan and fix on check 05: drafted walls that meet fillets and chamfers.

    Plate 100 x 80 x 8. On it:
      A  a 30 x 30 boss, 25 tall, walls drafted 3° (lean in), its four slanted corner edges filleted R4 and its
         top edges filleted R2: every drafted wall sits between two convex fillets and under a third;
      B  a 30 x 20 boss, 20 tall, drafted 2°, top edges chamfered 2 mm, sharp corners, a concave R3 fillet
         where it meets the plate;
      C  a 35 x 25 pocket, 6 deep, walls drafted 5° (narrower at the floor), a concave R2 fillet round the floor;
      D  a 40 x 4 rib, 15 tall, both long faces drafted 1.5°, concave R1.5 fillets at its base.
    Check 05 should list every drafted wall; the straightening step has to cope with the fillet or chamfer at
    each wall's edges.
    """
    import math
    from OCP.Bnd import Bnd_Box
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
    from OCP.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    def static(cls, name):
        return getattr(cls, name + "_s", None) or getattr(cls, name)

    def box(x0, y0, z0, dx, dy, dz):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), dx, dy, dz).Shape()

    def bbox(shape):
        bb = Bnd_Box()
        static(BRepBndLib, "Add")(shape, bb, False)
        lo, hi = bb.CornerMin(), bb.CornerMax()
        return (lo.X(), lo.Y(), lo.Z()), (hi.X(), hi.Y(), hi.Z())

    def edges_where(shape, pred):
        out = []
        ex = TopExp_Explorer(shape, TopAbs_EDGE)
        while ex.More():
            e = static(TopoDS, "Edge")(ex.Current())
            ex.Next()
            lo, hi = bbox(e)
            if pred(lo, hi):
                out.append(e)
        return out

    def draft(shape, deg, z_neutral, which=lambda n: abs(n.Z()) < 0.5):
        """Lean the side walls of a box by `deg` about a horizontal neutral plane (positive = lean in going up)."""
        op = BRepOffsetAPI_DraftAngle(shape)
        up = gp_Dir(0, 0, 1)
        neutral = gp_Pln(gp_Pnt(0, 0, z_neutral), up)
        ex = TopExp_Explorer(shape, TopAbs_FACE)
        while ex.More():
            f = static(TopoDS, "Face")(ex.Current())
            ex.Next()
            n = BRepAdaptor_Surface(f).Plane().Axis().Direction()
            if which(n):
                op.Add(f, up, math.radians(deg), neutral, True)
                assert op.AddDone(), "draft refused"
        op.Build()
        assert op.IsDone(), "draft failed"
        return op.Shape()

    def fillet(shape, r, edges):
        assert edges, "no edges to fillet"
        mk = BRepFilletAPI_MakeFillet(shape)
        for e in edges:
            mk.Add(r, e)
        mk.Build()
        assert mk.IsDone(), f"fillet R{r} failed"
        return mk.Shape()

    def chamfer(shape, d, edges):
        assert edges, "no edges to chamfer"
        mk = BRepFilletAPI_MakeChamfer(shape)
        for e in edges:
            mk.Add(d, e)
        mk.Build()
        assert mk.IsDone(), f"chamfer {d} failed"
        return mk.Shape()

    near = lambda a, b: abs(a - b) < 0.05
    inside = lambda lo, hi, x0, x1, y0, y1: lo[0] > x0 and hi[0] < x1 and lo[1] > y0 and hi[1] < y1

    plate = box(0, 0, 0, 100, 80, 8)

    # A: drafted boss, corner fillets R4 on the slanted edges, R2 round the top
    a = draft(box(10, 10, 8, 30, 30, 25), 3.0, 8.0)
    a = fillet(a, 4.0, edges_where(a, lambda lo, hi: hi[2] - lo[2] > 20))                 # the four slanted corners
    a = fillet(a, 2.0, edges_where(a, lambda lo, hi: near(lo[2], 33) and near(hi[2], 33)))  # the top rim

    # B: drafted boss, 2 mm chamfer round the top (the base fillet comes after the fuse)
    b = draft(box(55, 10, 8, 30, 20, 20), 2.0, 8.0)
    b = chamfer(b, 2.0, edges_where(b, lambda lo, hi: near(lo[2], 28) and near(hi[2], 28)))

    # D: drafted rib, long faces only
    d = draft(box(10, 55, 8, 40, 4, 15), 1.5, 8.0, which=lambda n: abs(n.Y()) > 0.5)

    shape = plate
    for tool in (a, b, d):
        shape = BRepAlgoAPI_Fuse(shape, tool).Shape()

    # C: drafted pocket: the tool narrows going down (negative lean), cut through the top
    c = draft(box(55, 45, 2, 35, 25, 7), -5.0, 8.0)
    shape = BRepAlgoAPI_Cut(shape, c).Shape()

    # concave fillets: B's base (z 8 inside its footprint), C's floor (z 2), D's base (the two long edges at z 8)
    shape = fillet(shape, 3.0, edges_where(shape, lambda lo, hi: near(lo[2], 8) and near(hi[2], 8)
                                           and inside(lo, hi, 54, 86, 9, 31)))
    shape = fillet(shape, 2.0, edges_where(shape, lambda lo, hi: near(lo[2], 2) and near(hi[2], 2)
                                           and inside(lo, hi, 54, 91, 44, 71)))
    shape = fillet(shape, 1.5, edges_where(shape, lambda lo, hi: near(lo[2], 8) and near(hi[2], 8)
                                           and inside(lo, hi, 9, 51, 54, 60) and hi[0] - lo[0] > 30))
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def boss_step(path: Path) -> None:
    """The floating-cylinder part for Scan and fix (Paul, 24/10/2026): one feature only.

    A 60 x 8 x 60 wall standing on the plate, a Ø16 round boss sticking 15 mm out of its face with a horizontal
    axis (along +Y), a Ø6 hole through the boss and the wall on the same axis. Printed like this, the underside of
    the round boss is a curved overhang that is awkward to support; the DfAM move is to make the boss square with
    chamfered edges (or just flatten its underside), so a plain block of support sits under a flat face.
    """
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def cyl(r, p, d, h):
        return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*p), gp_Dir(*d)), r, h).Shape()

    wall = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 60, 8, 60).Shape()
    boss = cyl(8.0, (30, 7.5, 35), (0, 1, 0), 15.5)                # starts inside the wall so the fuse is clean
    shape = BRepAlgoAPI_Fuse(wall, boss).Shape()
    shape = BRepAlgoAPI_Cut(shape, cyl(3.0, (30, -1, 35), (0, 1, 0), 26)).Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def bellmouth_step(path: Path) -> None:
    """A thin revolved shell with a flared lip, the shape of a real cowl inlet (Paul, 29/10/2026): the first
    sheet-like test part, where every earlier one is a chunky solid.

    A 1.5 mm skin revolved about Z: a flat lip ring (Ø55 opening, 0.6 mm wide) at z = 0, from which the outer skin
    flares out on a quarter-ellipse (tangent to the flat at the lip, vertical by z = 15, Ø80 there), a straight
    Ø80 band up to z = 25 and a flange ring out to Ø90. Printed lip down, the outer skin leaves the lip almost
    horizontal and only reaches 45° about 3 mm up: a ring of overhang right at the bottom, listed by check 01
    as a flared lip. A slot through the skin higher up proves the lip fixes leave the rest alone.
    """
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeRevol
    from OCP.GeomAPI import GeomAPI_PointsToBSpline
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.collections import Array1_gp_Pnt                 # OCP 8: TColgp_Array1OfPnt lives here

    r_bore, r_lip, t = 27.5, 28.1, 1.5                     # the opening, where the skin leaves the flat, the skin
    r_out, z_flare, z_top, r_flange = 40.1, 15.0, 25.0, 45.0

    def flare(r0, run, z0, rise):
        """A quarter-ellipse from (r0, z0), flat there, to (r0 + run, z0 + rise), vertical there, as a B-spline."""
        n = 25
        pts = Array1_gp_Pnt(1, n)
        for i in range(n):
            a = np.pi / 2 * i / (n - 1)
            pts.SetValue(i + 1, gp_Pnt(r0 + run * np.sin(a), 0.0, z0 + rise * (1.0 - np.cos(a))))
        return BRepBuilderAPI_MakeEdge(GeomAPI_PointsToBSpline(pts, 3, 8).Curve()).Edge()

    def line(a, b):
        return BRepBuilderAPI_MakeEdge(gp_Pnt(a[0], 0.0, a[1]), gp_Pnt(b[0], 0.0, b[1])).Edge()

    wire = BRepBuilderAPI_MakeWire()
    wire.Add(line((r_bore, 0.0), (r_lip, 0.0)))                                  # the lip ring
    wire.Add(flare(r_lip, r_out - r_lip, 0.0, z_flare))                         # outer skin
    wire.Add(line((r_out, z_flare), (r_out, z_top)))                            # outer band
    wire.Add(line((r_out, z_top), (r_flange, z_top)))                           # flange underside
    wire.Add(line((r_flange, z_top), (r_flange, z_top + t)))
    wire.Add(line((r_flange, z_top + t), (r_out - t, z_top + t)))               # flange top
    wire.Add(line((r_out - t, z_top + t), (r_out - t, z_flare)))                # inner band
    inner = flare(r_lip, r_out - t - r_lip, t, z_flare - t)                    # inner skin, the outer one lifted by t
    wire.Add(inner)                                                             # MakeWire orients it
    wire.Add(line((r_lip, t), (r_bore, t)))                                     # top of the lip ring
    wire.Add(line((r_bore, t), (r_bore, 0.0)))                                  # the opening
    face = BRepBuilderAPI_MakeFace(wire.Wire(), True).Face()
    shape = BRepPrimAPI_MakeRevol(face, gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 2.0 * np.pi).Shape()
    slot = BRepPrimAPI_MakeBox(gp_Pnt(30.0, -3.0, 9.0), 20.0, 6.0, 4.0).Shape()  # a slot through the skin at +X
    shape = BRepAlgoAPI_Cut(shape, slot).Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def slot_step(path: Path) -> None:
    """Slots and a ring fillet for Scan and fix (Paul's cowl, 29/10/2026): an 80 x 8 x 60 wall standing on the
    plate with a sideways obround slot (6.4 wide, 14 long, elongated along X) and an upright one (6 wide, 12 tall)
    through it along Y, so check 06 lists two horizontal slots (not check 03 two "fillets"); and a shelf off the
    wall's face with a Ø16 boss hanging below it, the boss's root filleted R2: a concave torus facing down, check
    03's curved fillet, one target however the kernel splits the ring.
    """
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.GeomAbs import GeomAbs_Circle
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    def box(x0, y0, z0, x1, y1, z1):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()

    def cyl(r, p, d, h):
        return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*p), gp_Dir(*d)), r, h).Shape()

    def obround(cx, cz, r, spacing, sideways):
        """Through the wall along Y: two Y cylinders and the box between them."""
        if sideways:
            a, b = (cx - spacing / 2, cz), (cx + spacing / 2, cz)
            mid = box(a[0], -1, cz - r, b[0], 9, cz + r)
        else:
            a, b = (cx, cz - spacing / 2), (cx, cz + spacing / 2)
            mid = box(cx - r, -1, a[1], cx + r, 9, b[1])
        tool = BRepAlgoAPI_Fuse(cyl(r, (a[0], -1, a[1]), (0, 1, 0), 10), cyl(r, (b[0], -1, b[1]), (0, 1, 0), 10)).Shape()
        return BRepAlgoAPI_Fuse(tool, mid).Shape()

    shape = box(0, 0, 0, 80, 8, 60)
    shape = BRepAlgoAPI_Cut(shape, obround(20, 20, 3.2, 7.0, True)).Shape()
    shape = BRepAlgoAPI_Cut(shape, obround(50, 20, 3.0, 6.0, False)).Shape()
    shape = BRepAlgoAPI_Fuse(shape, box(30, 7.5, 40, 70, 31, 48)).Shape()         # the shelf (wide enough for a chamfer ring round the boss)
    shape = BRepAlgoAPI_Fuse(shape, cyl(8.0, (50, 18, 30), (0, 0, 1), 10.5)).Shape()  # the boss hanging below it
    # R2 fillet on the circle where the boss meets the shelf's underside (radius 8, at z = 40)
    mk = BRepFilletAPI_MakeFillet(shape)
    face = getattr(TopoDS, "Edge_s", None) or TopoDS.Edge
    ex = TopExp_Explorer(shape, TopAbs_EDGE)
    while ex.More():
        e = face(ex.Current())
        c = BRepAdaptor_Curve(e)
        if c.GetType() == GeomAbs_Circle:
            circ = c.Circle()
            if abs(circ.Radius() - 8.0) < 1e-6 and abs(circ.Location().Z() - 40.0) < 1e-6:
                mk.Add(2.0, e)
        ex.Next()
    mk.Build()
    if mk.IsDone():
        shape = mk.Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def lip_step(path: Path) -> None:
    """Lips for Scan and fix (Paul's 800 x 600 panel, 07/12/2026): an 80 x 8 x 60 wall standing on the plate with
    a buttress at each end, an 8 mm lip 4 mm thick along the top of its front face between the buttresses (closed
    both ends, the panel's case), a lower 6 mm lip along the back face closed at one end by a block and free at the
    other, and a 1.5 mm lip off a buttress that must stay a "short lip" (amber, no fix). Check 02 lists two lips
    and one short lip."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def box(x0, y0, z0, x1, y1, z1):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()

    shape = box(0, 0, 0, 80, 8, 60)                                     # the wall
    shape = BRepAlgoAPI_Fuse(shape, box(-6, 0, 0, 0, 16, 60)).Shape()   # buttresses, reaching out as far as the lip
    shape = BRepAlgoAPI_Fuse(shape, box(80, 0, 0, 86, 16, 60)).Shape()
    shape = BRepAlgoAPI_Fuse(shape, box(0, 8, 56, 80, 16, 60)).Shape()  # the front lip, 8 out, 4 thick, closed both ends
    shape = BRepAlgoAPI_Fuse(shape, box(70, -6, 0, 80, 0, 60)).Shape()  # a block on the back, closing one end of the back lip
    shape = BRepAlgoAPI_Fuse(shape, box(10, -6, 40, 70, 0, 44)).Shape() # the back lip, 6 out, one end closed, one free
    shape = BRepAlgoAPI_Fuse(shape, box(-6, 16, 57, 0, 17.5, 60)).Shape()   # a 1.5 mm lip off a buttress: short, amber
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def _window_wall(path: Path, wall: tuple, windows: list[tuple]) -> None:
    """A wall standing on the plate (x1, thickness, z1 from the origin) with rectangular windows cut through it,
    each (x0, x1, z0, z1)."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    x1, thick, z1 = wall
    shape = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), gp_Pnt(x1, thick, z1)).Shape()
    for wx0, wx1, wz0, wz1 in windows:
        shape = BRepAlgoAPI_Cut(shape, BRepPrimAPI_MakeBox(gp_Pnt(wx0, -1, wz0), gp_Pnt(wx1, thick + 1, wz1)).Shape()).Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def window_step(path: Path) -> None:
    """Long bridges for Scan and Fix (Paul's filter housing, 10/12/2026: window openings 41 to 175 mm wide through
    thin walls): a 190 x 6 x 70 wall with a 60 x 40 window, a 50 x 25 window and a 30 x 25 window through it.
    Check 02 lists two bridges over 40 mm, red, and one of 30 mm, amber; all three are targets and all are tall
    enough for 45° corners down to 20 mm of flat, or a 45° peak."""
    _window_wall(path, (190, 6, 70), [(10, 70, 20, 60), (85, 135, 35, 60), (150, 180, 35, 60)])


def window_low_step(path: Path) -> None:
    """A wide, low window: 60 x 8 through a 100 x 6 x 40 wall. The bridge is red and the wall under each end runs
    only 8 mm down: the corners start at 40 mm of flat and 38° (the bridge goes amber, not green), and a peak
    does not fit at any angle the option allows, so it is refused."""
    _window_wall(path, (100, 6, 40), [(20, 80, 22, 30)])


def window_round_step(path: Path) -> None:
    """A window with rounded corners, the housing's commonest opening: 70 x 40 with R8 corners through a
    100 x 4 x 70 wall. The flat top between the fillets is 54 mm, a red bridge (it read as a ceiling with nothing
    under any edge before the fillets counted as anchors), and the corners run through the fillets to the walls."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    cutter = BRepPrimAPI_MakeBox(gp_Pnt(15, -1, 15), gp_Pnt(85, 5, 55)).Shape()
    mk = BRepFilletAPI_MakeFillet(cutter)
    ex = TopExp_Explorer(cutter, TopAbs_EDGE)
    seen = []
    while ex.More():
        edge = (getattr(TopoDS, "Edge_s", None) or TopoDS.Edge)(ex.Current())
        c = BRepAdaptor_Curve(edge)
        a, b = c.Value(c.FirstParameter()), c.Value(c.LastParameter())
        key = (round(min(a.X(), b.X()), 3), round(min(a.Z(), b.Z()), 3))
        if abs(a.X() - b.X()) < 1e-6 and abs(a.Z() - b.Z()) < 1e-6 and key not in seen:   # the four edges along Y
            seen.append(key)
            mk.Add(8.0, edge)
        ex.Next()
    wall = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), gp_Pnt(100, 4, 70)).Shape()
    shape = BRepAlgoAPI_Cut(wall, mk.Shape()).Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def window_mid_step(path: Path) -> None:
    """A strip held part-way along (the housing's 175 mm strips over a crossing wall, and its window tops that run
    along a thicker stretch of wall): a 120 x 40 window through a 150 x 4 x 70 wall, with a 4 x 2 post standing in
    it under the top, half the wall's thickness. The top is one ceiling 120 mm long; its lines bridge from the
    wall to the post and from the post to the wall, so check 02 lists a 65 mm bridge and a 51 mm one, each with
    its own corners."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def box(x0, y0, z0, x1, y1, z1):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()

    shape = BRepAlgoAPI_Cut(box(0, 0, 0, 150, 4, 70), box(15, -1, 20, 135, 5, 60)).Shape()
    shape = BRepAlgoAPI_Fuse(shape, box(80, 0, 20, 84, 2, 60)).Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def window_tee_step(path: Path) -> None:
    """Two walls that cross share one underside (the housing's partitions, hung between the outer walls): a beam
    100 long, 4 thick and 30 tall with a 46 mm stem off its side at x = 20, both 50 mm up, carried by a post at
    each of the three ends. The underside is one T. Check 02 lists the long arm as a 100 mm bridge with corners
    to offer, and the stem as a 46 mm bridge that hangs from the arm (no fix). Once the arm has its corners the
    stem's end lands on one of them and becomes a target itself."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def box(x0, y0, z0, x1, y1, z1):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()

    shape = box(0, 0, 50, 100, 4, 80)                                       # the long arm
    for part in (box(20, 4, 50, 24, 50, 80),                                # the stem
                 box(-8, -2, 0, 0, 6, 80), box(100, -2, 0, 108, 6, 80),      # a post at each end of the arm
                 box(18, 50, 0, 26, 58, 80)):                                # and one at the end of the stem
        shape = BRepAlgoAPI_Fuse(shape, part).Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def offplate_step(path: Path) -> None:
    """A bottom that is not flat (the housing's modules sit 0.2 to 0.5 mm out of level): two 40 x 10 x 20 blocks
    side by side, the second 0.4 mm higher. Check 02 lists its underside as 0.4 mm above the plate, and the fix
    extends it down."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    shape = BRepAlgoAPI_Fuse(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), gp_Pnt(40, 10, 20)).Shape(),
                             BRepPrimAPI_MakeBox(gp_Pnt(40, 0, 0.4), gp_Pnt(80, 10, 20.4)).Shape()).Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def tutorial_bracket_step(path: Path) -> None:
    """The tutorial's sample part (Paul, 08/12/2026: "a part that fails on all DfAM requirements... some form of
    injection moulded wall bracket"): a 90 x 60 x 6 back plate lying flat, as moulded, with every kind of thing
    the ten checks look for and every kind of fix Scan and fix knows.

      drafted boss      20 x 20 x 12 on the plate, its four walls drafted 2 deg (check 05, four "drafted walls")
      fixing hole       dia 6 through the plate with a dia 10 counterbore from below (07, "floating hole")
      thin rib          a 0.7 mm fin 14 tall (10, thin wall)
      the wall          a 4 mm wall 34 tall along X, square to the plate, carrying:
        dia 8 hole      along Y through it (06, "horizontal hole")
        slot            6 x 14 sideways through it (06, "horizontal slot")
        round boss      dia 14 on its side off the back of the wall with a dia 6 hole (01 "round boss", 06 hole)
        lip             8 mm out, 4 thick, along the top of the back face (02, "lip")
        shelf           20 mm out from the front face, 4 thick, with an R6 fillet underneath where it meets the
                        wall (03 "fillet under an overhang") and a 65 deg wedge under its front edge (01 red);
                        the flat between them is a cantilever (02)
      supports (08) follow from the shelf, the lip and the boss; sharp edges (04) are everywhere.
    """
    import math
    from OCP.Bnd import Bnd_Box
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCP.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pln, gp_Pnt, gp_Vec
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    def static(cls, name):
        return getattr(cls, name + "_s", None) or getattr(cls, name)

    def box(x0, y0, z0, x1, y1, z1):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()

    def cyl(r, p, d, h):
        return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*p), gp_Dir(*d)), r, h).Shape()

    def fuse(a, b):
        op = BRepAlgoAPI_Fuse(a, b)
        assert op.IsDone(), "fuse failed"
        return op.Shape()

    def cut(a, b):
        op = BRepAlgoAPI_Cut(a, b)
        assert op.IsDone(), "cut failed"
        return op.Shape()

    def bbox(shape):
        bb = Bnd_Box()
        static(BRepBndLib, "Add")(shape, bb, False)
        lo, hi = bb.CornerMin(), bb.CornerMax()
        return (lo.X(), lo.Y(), lo.Z()), (hi.X(), hi.Y(), hi.Z())

    def draft_walls(shape, deg, z_neutral):
        op = BRepOffsetAPI_DraftAngle(shape)
        up = gp_Dir(0, 0, 1)
        neutral = gp_Pln(gp_Pnt(0, 0, z_neutral), up)
        ex = TopExp_Explorer(shape, TopAbs_FACE)
        while ex.More():
            f = static(TopoDS, "Face")(ex.Current())
            ex.Next()
            n = BRepAdaptor_Surface(f).Plane().Axis().Direction()
            if abs(n.Z()) < 0.5:
                op.Add(f, up, math.radians(deg), neutral, True)
                assert op.AddDone(), "draft refused"
        op.Build()
        assert op.IsDone(), "draft failed"
        return op.Shape()

    def wedge_yz(pts_yz, x0, x1):
        """A prism along X from a (y, z) polygon."""
        poly = BRepBuilderAPI_MakePolygon()
        for y, z in pts_yz:
            poly.Add(gp_Pnt(x0, y, z))
        poly.Close()
        face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
        return BRepPrimAPI_MakePrism(face, gp_Vec(x1 - x0, 0, 0)).Shape()

    near = lambda a, b: abs(a - b) < 0.05
    shape = box(0, 0, 0, 90, 60, 6)                                              # the plate, flat
    shape = fuse(shape, draft_walls(box(8, 8, 6, 28, 28, 18), 2.0, 6.0))          # the drafted boss (05)
    shape = fuse(shape, box(32, 8, 6, 32.7, 50, 20))                             # the 0.7 mm rib (10)
    shape = fuse(shape, box(36, 34, 6, 90, 38, 40))                              # the wall
    shape = fuse(shape, box(46, 14, 20, 78, 34.5, 24))                           # the shelf, into the wall
    shape = fuse(shape, wedge_yz([(14, 20.01), (18, 20.01), (14, 20.01 - 4 * math.tan(math.radians(25)))], 46, 78))  # 65 deg wedge (01)
    shape = fuse(shape, box(40, 37.5, 36, 86, 46, 40))                           # the lip (02), into the wall
    shape = fuse(shape, cyl(7.0, (80, 37.5, 28), (0, 1, 0), 14.5))               # the round boss on its side (01)
    # the R6 fillet under the shelf where it meets the wall (03): the edge along X at y 34, z 20
    mk = BRepFilletAPI_MakeFillet(shape)
    found = 0
    ex = TopExp_Explorer(shape, TopAbs_EDGE)
    while ex.More():
        e = static(TopoDS, "Edge")(ex.Current())
        ex.Next()
        lo, hi = bbox(e)
        if near(lo[1], 34) and near(hi[1], 34) and near(lo[2], 20) and near(hi[2], 20) and hi[0] - lo[0] > 20:
            print("   fillet edge candidate", [round(v, 2) for v in lo], [round(v, 2) for v in hi])
            mk.Add(6.0, e)
            found += 1
    assert found >= 1, f"fillet edge: found {found}"
    mk.Build()
    assert mk.IsDone(), "fillet failed"
    shape = mk.Shape()
    for tool in (cyl(3.0, (18, 45, -1), (0, 0, 1), 8), cyl(5.0, (18, 45, -1), (0, 0, 1), 4),       # fixing hole + counterbore (07)
                 cyl(4.0, (44, 30, 30), (0, 1, 0), 20),                                               # dia 8 through the wall (06)
                 cyl(3.0, (80, 30, 28), (0, 1, 0), 30)):                                              # dia 6 through the boss and wall
        shape = cut(shape, tool)
    slot = fuse(fuse(cyl(3.0, (58, 30, 30), (0, 1, 0), 20), cyl(3.0, (66, 30, 30), (0, 1, 0), 20)), box(58, 30, 27, 66, 50, 33))
    shape = cut(shape, slot)                                                                          # the sideways slot (06)
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))
    bundled = HERE.parents[1] / "assets" / "tutorial" / "bracket.step"
    bundled.parent.mkdir(parents=True, exist_ok=True)
    bundled.write_bytes(Path(path).read_bytes())


def shelf_hole_step(path: Path) -> None:
    """A shelf with an R6 fillet under it on a 4 mm wall, and a dia 8 hole through the wall right under the shelf
    (Paul, 08/12/2026: the tutorial bracket's lip chamfer fused over the holes behind it). Check 03 flags the
    fillet; its chamfer and smaller-fillet options must be REFUSED by the clearance check (the band under the shelf
    covers the hole's opening) and the corner left for support; Remove still builds. The hole is a check 06 target
    of its own."""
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

    def static(cls, name):
        return getattr(cls, name + "_s", None) or getattr(cls, name)

    def box(x0, y0, z0, x1, y1, z1):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()

    def fuse(a, b):
        op = BRepAlgoAPI_Fuse(a, b)
        assert op.IsDone(), "fuse failed"
        return op.Shape()

    def bbox(shape):
        bb = Bnd_Box()
        static(BRepBndLib, "Add")(shape, bb, False)
        lo, hi = bb.CornerMin(), bb.CornerMax()
        return (lo.X(), lo.Y(), lo.Z()), (hi.X(), hi.Y(), hi.Z())

    near = lambda a, b: abs(a - b) < 0.05
    shape = box(0, 0, 0, 60, 40, 6)                                              # the plate
    shape = fuse(shape, box(0, 30, 6, 60, 34, 40))                               # the wall, front face y = 30
    shape = fuse(shape, box(0, 14, 20, 60, 30.5, 24))                            # the shelf, into the wall
    mk = BRepFilletAPI_MakeFillet(shape)
    found = 0
    ex = TopExp_Explorer(shape, TopAbs_EDGE)
    while ex.More():
        e = static(TopoDS, "Edge")(ex.Current())
        ex.Next()
        lo, hi = bbox(e)
        if near(lo[1], 30) and near(hi[1], 30) and near(lo[2], 20) and near(hi[2], 20) and hi[0] - lo[0] > 20:
            mk.Add(6.0, e)
            found += 1
    assert found >= 1, f"fillet edge: found {found}"
    mk.Build()
    assert mk.IsDone(), "fillet failed"
    shape = mk.Shape()
    tool = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(30, 20, 15), gp_Dir(0, 1, 0)), 4.0, 20).Shape()   # dia 8 under the shelf
    op = BRepAlgoAPI_Cut(shape, tool)
    assert op.IsDone(), "cut failed"
    shape = op.Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def shelf_step(path: Path) -> None:
    """Three flat faces hanging from a wall on one edge, as a moulded trim has them by the dozen (the first
    training part, 11/12/2026): check 02 lists each as a cantilever and Scan and Fix puts a wedge under it.

      plain tab      12 wide, 6 out, off an upright wall: the wedge lands 6 mm down
      cut corners    16 wide, 8.5 out, its two outer corners cut off at 45: the wedge keeps that outline
      leaning wall   a tab 12 wide off a wall that leans 15 degrees away under it: the wedge follows the wall
                     down until its slope catches it up, half as far again as the tab is wide
    """
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakePrism
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def box(x0, y0, z0, x1, y1, z1):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()

    def fuse(a, b):
        op = BRepAlgoAPI_Fuse(a, b)
        assert op.IsDone(), "fuse failed"
        return op.Shape()

    shape = box(0, 0, 0, 60, 62, 6)                                              # the plate
    shape = fuse(shape, box(0, 30, 6, 60, 34, 40))                               # the upright wall, front face y = 30
    shape = fuse(shape, box(8, 24, 24, 20, 30.5, 27))                            # the plain tab
    poly = BRepBuilderAPI_MakePolygon()
    for x, y in ((30, 30.5), (46, 30.5), (46, 25), (43, 22), (33, 22), (30, 25)):
        poly.Add(gp_Pnt(x, y, 28))
    poly.Close()
    tab = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(poly.Wire(), True).Face(), gp_Vec(0, 0, 3)).Shape()
    shape = fuse(shape, tab)                                                     # the tab with cut corners
    poly = BRepBuilderAPI_MakePolygon()
    for y, z in ((52, 6), (56, 6), (48, 36), (44, 36)):                          # leans toward -y as it rises
        poly.Add(gp_Pnt(0, y, z))
    poly.Close()
    lean = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(poly.Wire(), True).Face(), gp_Vec(28, 0, 0)).Shape()
    shape = fuse(shape, lean)
    shape = fuse(shape, box(8, 40, 26, 20, 47.5, 29))                            # the tab off the leaning wall
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def shelf_twin_step(path: Path) -> None:
    """A part with symmetry, as the first training part has (Paul, 11/12/2026: "it could have been joined together
    instead"): each feature hanging from the wall has its twin standing under it.

      twin tabs      two tabs 12 wide and 6 out, one 11 mm above the other: the upper one's underside can take a
                     wedge, or be joined to the top of its twin (the first choice: it IS its twin)
      rib ends       two thin ribs 1.4 thick standing 10 out of the wall, one above the other: the upper one's
                     underside hangs from an edge too short for a wedge, and the join is its only fix
      the lower tab and rib hang over the plate, which is under everything and nobody's twin: wedge first there
    """
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def box(x0, y0, z0, x1, y1, z1):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()

    shape = box(0, 0, 0, 60, 40, 6)                                              # the plate
    for part in (box(0, 30, 6, 60, 34, 44),                                      # the upright wall, front face y = 30
                 box(8, 24, 30, 20, 30.5, 33), box(8, 24, 16, 20, 30.5, 19),     # the twin tabs
                 box(40, 20, 30, 41.4, 30.5, 34), box(40, 20, 16, 41.4, 30.5, 20)):  # the twin ribs
        op = BRepAlgoAPI_Fuse(shape, part)
        assert op.IsDone(), "fuse failed"
        shape = op.Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def shelf_frames_step(path: Path) -> None:
    """Twin clip frames: two shelves 16 wide and 8 out, each with an 8 x 3 window through it, one 13 mm above the
    other. A wedge is refused under both (it would be built under the window). The upper frame can be joined to
    its twin, and the window stays open down the middle of the join."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def box(x0, y0, z0, x1, y1, z1):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()

    shape = BRepAlgoAPI_Fuse(box(0, 0, 0, 40, 40, 6), box(0, 30, 6, 40, 34, 44)).Shape()
    for z in (31, 15):
        frame = BRepAlgoAPI_Cut(box(12, 22, z, 28, 30.5, z + 3), box(16, 24, z - 1, 24, 27, z + 4))
        assert frame.IsDone(), "window cut failed"
        shape = BRepAlgoAPI_Fuse(shape, frame.Shape()).Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def shelf_window_step(path: Path) -> None:
    """A clip frame: a shelf 16 wide and 8 out of an upright wall with an 8 x 3 window through it. Check 02 lists
    it as a cantilever. A wedge under it is refused (it would be built under the window), so since 0.6.13 the one
    option offered is the join: the frame carried straight down onto the plate under it, window and all."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def box(x0, y0, z0, x1, y1, z1):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()

    shape = BRepAlgoAPI_Fuse(box(0, 0, 0, 40, 40, 6), box(0, 30, 6, 40, 34, 40)).Shape()
    frame = BRepAlgoAPI_Cut(box(12, 22, 28, 28, 30.5, 31), box(16, 24, 27, 24, 27, 32))
    assert frame.IsDone(), "window cut failed"
    shape = BRepAlgoAPI_Fuse(shape, frame.Shape()).Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def shelf_plate_step(path: Path) -> None:
    """Features hanging over the bare build plate (0.6.15, Paul, 14/12/2026: "add the support from the build plate
    option too"): an upright wall standing on the plate with nothing of the part under what hangs from it.

      tab         12 wide and 6 out, 20 mm up: a wedge (the first choice) or a custom support standing on the plate
      clip frame  16 wide and 8 out with an 8 x 3 window through it, 24 mm up: no wedge under a window and nothing
                  to join it to, so the support is the one option, a hollow block with the window left open
      rib end     1.4 thick and 10 out, 12 mm up: its edge is too short to stand a wedge on, the support again
    """
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def box(x0, y0, z0, x1, y1, z1):
        return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()

    frame = BRepAlgoAPI_Cut(box(26, 22, 24, 42, 30.5, 27), box(30, 24, 23, 38, 27, 28))
    assert frame.IsDone(), "window cut failed"
    shape = box(0, 30, 0, 70, 36, 40)                                            # the wall, front face y = 30
    for part in (box(6, 24, 20, 18, 30.5, 23), frame.Shape(), box(54, 20, 12, 55.4, 30.5, 16)):
        op = BRepAlgoAPI_Fuse(shape, part)
        assert op.IsDone(), "fuse failed"
        shape = op.Shape()
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214")
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))


def main(only: set[str] | None = None) -> None:
    """Write every model, or only the named ones (python make_test_models.py draft_complex)."""
    for name, fn in (("bracket", bracket), ("bridge", bridge), ("fillet", fillet), ("draft", draft),
                     ("holes", holes), ("thin", thin), ("everything", everything)):
        if only and name not in only:
            continue
        m = fn()
        out = HERE / f"dfam_test_{name}.stl"
        m.export(out)
        print(f"wrote {out.name:24s} watertight={m.is_watertight!s:5s} extents={np.round(m.extents, 2)} faces={len(m.faces)}")
    for name, fn in (("holes", holes_step), ("bracket", bracket_step), ("fillet", fillet_step), ("draft", draft_step),
                     ("draft_complex", draft_complex_step), ("boss", boss_step), ("bellmouth", bellmouth_step),
                     ("slot", slot_step), ("lip", lip_step), ("tutorial", tutorial_bracket_step),
                     ("shelf_hole", shelf_hole_step), ("window", window_step), ("window_low", window_low_step),
                     ("window_round", window_round_step), ("window_mid", window_mid_step),
                     ("window_tee", window_tee_step), ("offplate", offplate_step), ("shelf", shelf_step),
                     ("shelf_window", shelf_window_step), ("shelf_twin", shelf_twin_step),
                     ("shelf_frames", shelf_frames_step), ("shelf_plate", shelf_plate_step)):
        if only and name not in only:
            continue
        step = HERE / f"dfam_test_{name}.step"
        fn(step)
        print(f"wrote {step.name:24s} {step.stat().st_size:,} bytes")


if __name__ == "__main__":
    import sys
    main(set(sys.argv[1:]) or None)
