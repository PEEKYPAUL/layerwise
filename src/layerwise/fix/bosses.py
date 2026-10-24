"""Boss fixes: the options for a round boss on its side (check 01, kind "round boss on its side").

A cylinder sticking out of a wall with a horizontal axis has a curved underside: an overhang that runs from
vertical to flat, awkward to support (the support has to follow the curve and scars it). Paul's DfAM move on his
own parts (24/10/2026): make the boss square with chamfered edges, or at least flatten its underside, so a plain
block of support sits under a flat face and comes away clean.

Data from the rule: axis, center, radius, length (from the Cylinder it measured), faces (B-rep face indices).

  square   the boss becomes a square of side 2r (the circle inscribed) with a 45° chamfer on all four long edges:
           one FUSE of an octagonal prism along the axis, then the coaxial hole(s) through the boss cut again.
           Nothing is removed, so the hole wall only gets thicker.
  flat     the boss keeps its round top and sides and loses its underside: a flat of the chosen width, with 45°
           chamfers up to the round sides. One CUT of a prism trimmed to the boss's own envelope, so nothing
           else nearby is touched.

The prism starts a little inside the wall the boss stands on (so the fuse merges cleanly) and runs to the boss's
free end; which end is the wall is found by probing just beyond each end of the cylinder.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.fix.base import FixOption, FixParam, Target
from layerwise.fix.holes import OPEN_MARGIN, PROUD, _common, _cut, _dir, _o, _pnt, _unit
from layerwise.model import LoadedModel
from layerwise.rules.base import PrinterProfile
from layerwise.rules.geometry import cylinders

INTO_WALL = 0.5       # mm the new boss reaches into the wall it stands on


class _Boss:
    """The boss's axis frame: start at the wall, run to the free end, u across, v up."""

    def __init__(self, model: LoadedModel, target: Target) -> None:
        data = target.data
        self.axis = _unit(data["axis"])
        self.center = np.asarray(data["center"], dtype=float)
        self.radius = float(data["radius"])
        self.length = float(data["length"])
        mesh = model.mesh
        tris = target.finding.triangles
        if tris is not None and len(tris):
            proj = mesh.vertices[np.unique(mesh.faces[np.asarray(tris, dtype=np.int64)])] @ self.axis
            lo, hi = float(proj.min()), float(proj.max())
            foot = self.center - float(self.center @ self.axis) * self.axis
            self.center = foot + self.axis * (lo + hi) / 2.0
            self.length = hi - lo
        # Which end stands on the wall: the end with material just beyond it
        attached = [False, False]
        if mesh.is_watertight:
            for i, sign in enumerate((-1.0, 1.0)):
                probe = self.center + sign * self.axis * (self.length / 2 + 0.5)
                try:
                    attached[i] = bool(mesh.contains(probe[None, :])[0])
                except Exception:
                    attached[i] = False
        if attached[1] and not attached[0]:
            self.axis = -self.axis                    # make the axis point from the wall to the free end
        self.free_end = not (attached[0] and attached[1])
        up = np.array([0.0, 0.0, 1.0])
        v = up - float(up @ self.axis) * self.axis
        if np.linalg.norm(v) < 1e-6:
            v = np.array([1.0, 0.0, 0.0]) - float(self.axis[0]) * self.axis
        self.v = _unit(v)
        self.u = _unit(np.cross(self.v, self.axis))

    @property
    def start(self) -> np.ndarray:
        """Just inside the wall."""
        return self.center - self.axis * (self.length / 2 + INTO_WALL)

    @property
    def wall(self) -> np.ndarray:
        return self.center - self.axis * (self.length / 2)

    @property
    def run(self) -> float:
        return self.length + INTO_WALL

    def at(self, origin: np.ndarray, a: float, b: float) -> np.ndarray:
        return origin + a * self.u + b * self.v


def _polygon_prism(o, boss: _Boss, origin: np.ndarray, pts2d: list, run: float):
    wire = o["BRepBuilderAPI_MakeWire"]()
    n = len(pts2d)
    for i in range(n):
        p, q = pts2d[i], pts2d[(i + 1) % n]
        wire.Add(o["BRepBuilderAPI_MakeEdge"](_pnt(o, boss.at(origin, *p)), _pnt(o, boss.at(origin, *q))).Edge())
    face = o["BRepBuilderAPI_MakeFace"](wire.Wire(), True).Face()
    vec = boss.axis * run
    return o["BRepPrimAPI_MakePrism"](face, o["gp_Vec"](float(vec[0]), float(vec[1]), float(vec[2]))).Shape()


def _recut_holes(o, model: LoadedModel, boss: _Boss, shape):
    """Cut again every hole that runs along the boss's axis through it (the fuse filled them)."""
    for c in cylinders(model):
        if not c.is_hole or c.radius >= boss.radius:
            continue
        ax = _unit(c.axis)
        if abs(float(ax @ boss.axis)) < 0.98:
            continue
        off = c.center - boss.center
        perp = off - float(off @ boss.axis) * boss.axis
        if float(np.linalg.norm(perp)) > 0.5:
            continue
        foot = boss.center + perp
        p0 = foot - boss.axis * (boss.length / 2 + INTO_WALL)
        tool = o["BRepPrimAPI_MakeCylinder"](o["gp_Ax2"](_pnt(o, p0), _dir(o, boss.axis)), float(c.radius),
                                             boss.run + OPEN_MARGIN).Shape()
        shape = _cut(o, shape, tool)
    return shape


def _fuse(o, shape, tool):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    op = BRepAlgoAPI_Fuse(shape, tool)
    if not op.IsDone():
        raise ValueError("boolean fuse failed")
    return op.Shape()


def build_square(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    boss = _Boss(model, target)
    r = boss.radius
    c = min(max(float(params["chamfer"]), 0.0), r - 0.1)
    pts = [(r - c, -r), (r, -r + c), (r, r - c), (r - c, r), (-r + c, r), (-r, r - c), (-r, -r + c), (-r + c, -r)]
    prism = _polygon_prism(o, boss, boss.start, pts, boss.run)
    shape = _fuse(o, model.shape, prism)
    return _recut_holes(o, model, boss, shape)


def build_flat(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    boss = _Boss(model, target)
    r = boss.radius
    w = min(max(float(params["flat"]), 0.5), 1.9 * r)              # the flat's width, a chord of the circle
    c = min(max(float(params["chamfer"]), 0.0), w / 2 - 0.1)       # the chamfer's leg along the flat
    zf = -math.sqrt(max(r * r - (w / 2) ** 2, 0.0))
    x0 = w / 2 - c                                                 # where the chamfer leaves the flat
    far = 2.0 * r
    # Everything below the flat and outside the two 45° chamfer lines, trimmed to the boss's envelope
    pts = [(-far, -far), (far, -far), (far, zf + far - x0), (x0, zf), (-x0, zf), (-far, zf + far - x0)]
    prism = _polygon_prism(o, boss, boss.wall, pts, boss.length + OPEN_MARGIN)
    envelope = o["BRepPrimAPI_MakeCylinder"](o["gp_Ax2"](_pnt(o, boss.wall), _dir(o, boss.axis)), r + PROUD,
                                             boss.length + OPEN_MARGIN).Shape()
    tool = _common(o, prism, envelope)
    return _cut(o, model.shape, tool)


def boss_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    r = float(target.data["radius"])
    octagon = round(max(min(r * (1.0 - math.tan(math.radians(22.5))), r - 0.5), 0.5) * 2) / 2
    return [
        FixOption("square", "Square with chamfers",
                  f"The boss becomes a {2 * r:.0f} mm square with a 45° chamfer on its four long edges (the round boss "
                  "fits inside it, so nothing is lost). A flat underside takes a plain block of support that comes away "
                  "clean; the chamfers keep the corners self-supporting.",
                  build_square, params=[FixParam("chamfer", "Chamfer", octagon, 0.5, max(r - 0.5, 0.5), 0.5, decimals=1)],
                  recommended=True,
                  note="The flat underside reads as a cantilever on check 02: it still needs support, but a simple one."),
        FixOption("flat", "Flat underside",
                  "The boss keeps its round top and sides and loses its underside: a flat of the chosen width with 45° "
                  "chamfers up to the round sides. The least change to the shape.",
                  build_flat, params=[FixParam("flat", "Flat", round(max(min(1.2 * r, 1.8 * r), 1.0), 1), 1.0, max(1.9 * r, 1.0), 0.5, decimals=3),
                                      FixParam("chamfer", "Chamfer", round(max(0.3 * r, 0.5), 1), 0.0, max(r, 0.5), 0.5, decimals=2)],
                  note="The flat underside reads as a cantilever on check 02: it still needs support, but a simple one. "
                       "Takes material off the boss, so check the hole wall is still thick enough."),
    ]
