"""The six generated sample parts behind File > Import Sample Part (the seventh is the tutorial's bracket).

Paul, 18/12/2026: "we should create 7 sample parts and it picks a random one each time the user clicks that button
so they can test features". Each part is a plausible thing to print, built to bring up a different handful of
checks and to give Scan and Fix something it can do. They are written to assets/samples as STEP (the app bundles
that folder) and they ARE in the repo, unlike the test parts: the app needs them to run.

    cable_clip       an arm hanging off a post over the base (check 02 cantilever: wedge, join or support), and a
                     cable-tie hole on its side (06)
    enclosure        an open-topped box with thin walls: a 30 mm window (02 bridge, amber), a 46 mm cable cut-out
                     (02 bridge, red), three vent slots (06) and a connector hole (06)
    moulded_cover    drafted walls (05) on a plinth with a chamfer round its top and a fillet round its foot, four
                     drafted posts, and a snap rib too thin to print well (10)
    duct_adapter     a thin revolved shell that leaves its lip almost flat (01 flared lip: fill, extend or trim)
                     under a bolted flange that hangs (02). Its flare is 12 out over 15 up on purpose: at 13.4 over
                     16 the Fill option built and changed nothing, and at 12 over 18 it was refused (a weakness of
                     that fix, found here, 18/12/2026, and not yet looked into)
    mounting_plate   lips along the top of its two walls (02 lip) and four holes counterbored from below (07)
    pillow_block     a round boss on its side off an upright plate (01 round boss) with a bore through it (06)

Run:  python tools/make_samples.py [name ...]      then  python tests/check_samples.py
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
                                BRepBuilderAPI_MakeWire)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
from OCP.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol
from OCP.GeomAbs import GeomAbs_Plane
from OCP.GeomAPI import GeomAPI_PointsToBSpline
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pln, gp_Pnt, gp_Vec
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "samples"


def static(cls, name):                               # OCP builds expose statics as Name_s or Name
    return getattr(cls, name + "_s", None) or getattr(cls, name)


def box(x0, y0, z0, x1, y1, z1):
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()


def cyl(r, p, d, h):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*p), gp_Dir(*d)), r, h).Shape()


def fuse(shape, *others):
    for other in others:
        op = BRepAlgoAPI_Fuse(shape, other)
        assert op.IsDone(), "fuse failed"
        shape = op.Shape()
    return shape


def cut(shape, *tools):
    for tool in tools:
        op = BRepAlgoAPI_Cut(shape, tool)
        assert op.IsDone(), "cut failed"
        shape = op.Shape()
    return shape


def bbox(shape):
    bb = Bnd_Box()
    static(BRepBndLib, "Add")(shape, bb, False)
    lo, hi = bb.CornerMin(), bb.CornerMax()
    return (lo.X(), lo.Y(), lo.Z()), (hi.X(), hi.Y(), hi.Z())


def prism(points, vec):
    """A solid from a flat polygon (3D points) pushed along vec."""
    poly = BRepBuilderAPI_MakePolygon()
    for p in points:
        poly.Add(gp_Pnt(*p))
    poly.Close()
    return BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(poly.Wire(), True).Face(), gp_Vec(*vec)).Shape()


def draft_walls(shape, deg, z_neutral):
    """Every upright flat face leaned in by deg about the level z_neutral, as a moulding is drawn."""
    op = BRepOffsetAPI_DraftAngle(shape)
    up = gp_Dir(0, 0, 1)
    neutral = gp_Pln(gp_Pnt(0, 0, z_neutral), up)
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        f = static(TopoDS, "Face")(ex.Current())
        ex.Next()
        surf = BRepAdaptor_Surface(f)
        if surf.GetType() == GeomAbs_Plane and abs(surf.Plane().Axis().Direction().Z()) < 0.5:
            op.Add(f, up, math.radians(deg), neutral, True)
            assert op.AddDone(), "draft refused"
    op.Build()
    assert op.IsDone(), "draft failed"
    return op.Shape()


def edges_where(shape, pred):
    """The edges whose bounding box (lo, hi) satisfies pred, each once."""
    out, seen = [], []
    ex = TopExp_Explorer(shape, TopAbs_EDGE)
    while ex.More():
        e = static(TopoDS, "Edge")(ex.Current())
        ex.Next()
        if any(e.IsSame(s) for s in seen):
            continue
        seen.append(e)
        if pred(*bbox(e)):
            out.append(e)
    return out


def fillet(shape, r, edges):
    assert edges, "no edge to fillet"
    mk = BRepFilletAPI_MakeFillet(shape)
    for e in edges:
        mk.Add(r, e)
    mk.Build()
    assert mk.IsDone(), "fillet failed"
    return mk.Shape()


def chamfer(shape, d, edges):
    assert edges, "no edge to chamfer"
    mk = BRepFilletAPI_MakeChamfer(shape)
    for e in edges:
        mk.Add(d, e)
    mk.Build()
    assert mk.IsDone(), "chamfer failed"
    return mk.Shape()


def near(a, b, tol=0.05):
    return abs(a - b) < tol


# ---- the parts -------------------------------------------------------------------------------------------
def cable_clip():
    shape = box(0, 0, 0, 84, 26, 4)                                   # the base, flat on the plate
    shape = fuse(shape, box(30, 0, 4, 40, 26, 36))                    # the post
    shape = fuse(shape, box(39.5, 0, 31, 64, 26, 36))                 # the arm: 24 out over the base, 5 thick
    return cut(shape, cyl(2.5, (35, -1, 14), (0, 1, 0), 28),          # the cable-tie hole, on its side through the post
               cyl(2.25, (12, 13, -1), (0, 0, 1), 6), cyl(2.25, (74, 13, -1), (0, 0, 1), 6))     # two fixing holes


def enclosure():
    shape = cut(box(0, 0, 0, 90, 56, 36), box(2.5, 2.5, 3, 87.5, 53.5, 37))      # 2.5 mm walls, 3 mm floor, open top
    for x, y in ((9, 9), (81, 9), (9, 47), (81, 47)):                              # four board standoffs
        shape = fuse(shape, cyl(3.5, (x, y, 2.5), (0, 0, 1), 9.5))
        shape = cut(shape, cyl(1.4, (x, y, 5), (0, 0, 1), 8))
    shape = cut(shape, box(12, -1, 14, 42, 3.5, 26))                               # front: a 30 mm display window
    shape = cut(shape, cyl(6.0, (62, -1, 20), (0, 1, 0), 4.5))                     # front: a connector hole
    shape = cut(shape, box(22, 52.5, 10, 68, 57, 24))                              # back: a 46 mm cable cut-out
    for z in (11.0, 19.0, 27.0):                                                   # right: three vent slots, 6 x 16
        slot = fuse(cyl(3.0, (86.5, 23, z), (1, 0, 0), 4.5), cyl(3.0, (86.5, 33, z), (1, 0, 0), 4.5),
                    box(86.5, 23, z - 3, 91, 33, z + 3))
        shape = cut(shape, slot)
    return shape


def moulded_cover():
    plinth = draft_walls(box(22, 16, 4, 78, 54, 18), 2.0, 4.0)                     # 56 x 38 x 14, walls leaning 2 deg
    plinth = chamfer(plinth, 2.0, edges_where(plinth, lambda lo, hi: near(lo[2], 18) and near(hi[2], 18)))
    shape = fuse(box(0, 0, 0, 100, 70, 4), plinth)
    foot = edges_where(shape, lambda lo, hi: near(lo[2], 4) and near(hi[2], 4) and lo[0] > 20 and hi[0] < 80
                       and lo[1] > 14 and hi[1] < 56)
    shape = fillet(shape, 3.0, foot)                                               # the fillet round the plinth's foot
    for x, y in ((4, 4), (86, 4), (4, 56), (86, 56)):                              # four drafted corner posts
        shape = fuse(shape, draft_walls(box(x, y, 4, x + 10, y + 10, 14), 3.0, 4.0))
    return fuse(shape, box(30, 60, 4, 70, 60.7, 12))                               # the snap rib: 0.7 mm, too thin


def duct_adapter():
    from OCP.collections import Array1_gp_Pnt            # OCP 8: TColgp_Array1OfPnt lives here
    r_bore, r_lip, t, tf = 30.0, 30.6, 1.5, 3.0          # the opening, where the skin leaves the flat, skin, flange
    r_out, z_flare, z_top, r_flange = 42.6, 15.0, 30.0, 54.0

    def flare(r0, run, z0, rise):
        """A quarter-ellipse from (r0, z0), flat there, to (r0 + run, z0 + rise), upright there."""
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
    wire.Add(line((r_flange, z_top), (r_flange, z_top + tf)))
    wire.Add(line((r_flange, z_top + tf), (r_out - t, z_top + tf)))             # flange top
    wire.Add(line((r_out - t, z_top + tf), (r_out - t, z_flare)))               # inner band
    wire.Add(flare(r_lip, r_out - t - r_lip, t, z_flare - t))                   # inner skin (MakeWire orients it)
    wire.Add(line((r_lip, t), (r_bore, t)))                                     # top of the lip ring
    wire.Add(line((r_bore, t), (r_bore, 0.0)))                                  # the opening
    face = BRepBuilderAPI_MakeFace(wire.Wire(), True).Face()
    shape = BRepPrimAPI_MakeRevol(face, gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 2.0 * np.pi).Shape()
    for deg in (45, 135, 225, 315):                                             # four bolt holes in the flange
        a = math.radians(deg)
        shape = cut(shape, cyl(2.25, (48.3 * math.cos(a), 48.3 * math.sin(a), z_top - 1), (0, 0, 1), tf + 2))
    return shape


def mounting_plate():
    shape = box(0, 0, 0, 110, 60, 5)                                   # the plate, flat
    shape = fuse(shape, box(0, 0, 5, 110, 4, 24), box(0, 56, 5, 110, 60, 24))        # a wall along each long side
    shape = fuse(shape, box(0, -8, 20, 110, 0.5, 24), box(0, 59.5, 20, 110, 68, 24))  # a lip off the top of each: 8 out
    for x, y in ((15, 16), (95, 16), (15, 44), (95, 44)):              # fixing holes, counterbored from below
        shape = cut(shape, cyl(2.75, (x, y, -1), (0, 0, 1), 7), cyl(5.0, (x, y, -1), (0, 0, 1), 3.5))
    return shape


def pillow_block():
    shape = box(0, 0, 0, 100, 40, 8)                                   # the foot
    shape = fuse(shape, box(20, 15, 8, 80, 25, 56))                    # the upright plate, 10 thick
    for x in (24.0, 70.0):                                             # two gussets behind it
        shape = fuse(shape, prism([(x, 24.5, 8), (x, 40, 8), (x, 24.5, 32)], (6, 0, 0)))
    shape = fuse(shape, cyl(13.0, (50, 15.5, 36), (0, -1, 0), 15.5))   # the round boss, on its side off the front
    return cut(shape, cyl(6.5, (50, -1, 36), (0, 1, 0), 27),           # the bore, through boss and plate
               cyl(3.25, (9, 20, -1), (0, 0, 1), 10), cyl(3.25, (91, 20, -1), (0, 0, 1), 10))   # two fixing holes


PARTS = {"cable_clip": cable_clip, "enclosure": enclosure, "moulded_cover": moulded_cover, "duct_adapter": duct_adapter,
         "mounting_plate": mounting_plate, "pillow_block": pillow_block}


def main(only: set[str]) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, build in PARTS.items():
        if only and name not in only:
            continue
        shape = build()
        assert BRepCheck_Analyzer(shape).IsValid(), f"{name}: the kernel calls the solid invalid"
        lo, hi = bbox(shape)
        writer = STEPControl_Writer()
        static(Interface_Static, "SetCVal")("write.step.schema", "AP214")
        writer.Transfer(shape, STEPControl_AsIs)
        writer.Write(str(OUT / f"{name}.step"))
        print(f"{name:16s} {hi[0] - lo[0]:6.1f} x {hi[1] - lo[1]:5.1f} x {hi[2] - lo[2]:5.1f} mm  -> {OUT / (name + '.step')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(set(sys.argv[1:])))
