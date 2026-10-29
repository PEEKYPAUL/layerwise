"""Flared-lip fixes: the options for a revolved skin that leaves its flat lip too shallow (check 01, kind
"flared lip").

A bell mouth, a cowl inlet, a filleted bottom edge on a round body: a surface of revolution (or a torus) whose
profile is tangent to the flat lip it starts from, so printed lip down its outer skin leaves the plate almost
horizontal and only reaches a printable angle a few millimetres up. The overhang is a ring right at the bottom,
where support scars the surface that matters. Paul's first real part (a 149 mm CATIA cowl, 29/10/2026) is a
1.5 mm skin of exactly this shape, and no CAD "delete face" survives it because the skin has two sides and
features blended into it.

Data from the rule: axis (unit, pointing up), center (on the axis at the lip's height), z_lip, r_lip (where the
skin leaves the flat), r_bore (the opening inside the lip), profile (the skin's (r, z) samples from the lip up,
sorted by z) and faces (B-rep face indices).

  fill     one FUSE of a solid ring revolved about the axis: a cone at the chosen angle from the station (where
           the skin first reaches that angle) down to the lip's plane, its inner boundary just inside the skin.
           Only the outside of the lip band changes; the opening, the inside and the height stay as they are.
           Recommended.
  extend   the same cone carried on below the lip until it meets the opening's radius (plus a small flat), so the
           outer form keeps the lip's own radius and the part grows longer. One FUSE.
  trim     one CUT: everything below the station comes off, so the skin starts at the chosen angle. The part gets
           shorter and the opening wider; the simplest change, and the biggest.

The station is read off the profile the rule sampled from the B-rep, never off the mesh, so it is exact. All
three tools are bodies of revolution about the lip's own axis, so the kernel never has to heal a face: the
features blended into the skin higher up (a side hole, say) are above the band and untouched.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.fix.base import FixOption, FixParam, Target
from layerwise.fix.bosses import _fuse
from layerwise.fix.holes import _cut, _dir, _o, _pnt, _unit
from layerwise.model import LoadedModel
from layerwise.rules.base import PrinterProfile

INSET = 0.3           # mm the fill's inner boundary sits inside the skin (the skin is at least 0.8 mm thick)
INNER_POINTS = 16     # samples along the inner boundary; chords of a concave profile fall inside the skin
BIG = 5000.0          # mm, a half-space for the trim


class _Flare:
    """The lip's axis frame: the profile plane is spanned by u (radial) and the axis (up)."""

    def __init__(self, target: Target) -> None:
        d = target.data
        self.axis = _unit(d["axis"])
        self.center = np.asarray(d["center"], dtype=float)
        self.z_lip = float(d["z_lip"])
        self.r_lip = float(d["r_lip"])
        self.r_bore = float(d["r_bore"])
        prof = np.asarray(d["profile"], dtype=float)
        self.profile = prof[np.argsort(prof[:, 1])]
        helper = np.array([1.0, 0.0, 0.0]) if abs(self.axis[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        self.u = _unit(helper - float(helper @ self.axis) * self.axis)

    @property
    def r_in(self) -> float:
        """Just inside the lip ring, where the fill's inner edge meets the lip's plane."""
        return max(self.r_lip - INSET, (self.r_bore + self.r_lip) / 2.0)

    def station(self, angle_deg: float) -> tuple[float, float]:
        """(r, z) of the lowest point on the skin above which it never leans past angle_deg."""
        r, z = self.profile[:, 0], self.profile[:, 1]
        dr, dz = np.diff(r), np.diff(z)
        slope = np.degrees(np.arctan2(np.abs(dr), np.maximum(dz, 1e-9)))     # from vertical, 90 = flat
        slope[dz <= 1e-6] = 90.0
        bad = np.flatnonzero(slope > angle_deg)
        i = int(bad[-1]) + 1 if len(bad) else 0
        if i == 0:
            raise ValueError("the skin already starts at that angle")
        if i >= len(r):
            raise ValueError("the skin never reaches that angle")
        return float(r[i]), float(z[i])

    def inner_path(self, z_station: float) -> list[tuple[float, float]]:
        """(r, z) points just inside the skin from the station down to the lip, descending."""
        r, z = self.profile[:, 0], self.profile[:, 1]
        zs = np.linspace(z_station, self.z_lip, INNER_POINTS + 1)[1:-1]
        return [(float(np.interp(zz, z, r)) - INSET, float(zz)) for zz in zs]

    def pt(self, r: float, z: float) -> np.ndarray:
        return self.center + r * self.u + (z - self.z_lip) * self.axis

    def revolve(self, o, pts2d: list[tuple[float, float]]):
        """A solid of revolution about the lip's axis from a closed (r, z) polygon."""
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
        from OCP.gp import gp_Ax1
        wire = o["BRepBuilderAPI_MakeWire"]()
        n = len(pts2d)
        for i in range(n):
            a, b = pts2d[i], pts2d[(i + 1) % n]
            if math.hypot(a[0] - b[0], a[1] - b[1]) < 1e-6:
                continue
            wire.Add(o["BRepBuilderAPI_MakeEdge"](_pnt(o, self.pt(*a)), _pnt(o, self.pt(*b))).Edge())
        face = o["BRepBuilderAPI_MakeFace"](wire.Wire(), True).Face()
        ax = gp_Ax1(_pnt(o, self.center), _dir(o, self.axis))
        return BRepPrimAPI_MakeRevol(face, ax, 2.0 * math.pi).Shape()


def _cone_polygon(flare: _Flare, angle: float, below: float | None) -> list[tuple[float, float]]:
    """The fill ring's profile: the cone, then back along the inside of the skin to the lip's plane.

    With `below` (the flat's width for the extension) the cone carries on past the lip's plane down to the
    opening's radius plus that flat; without it the cone stops at the lip's plane.
    """
    r_st, z_st = flare.station(angle)
    t = math.tan(math.radians(angle))
    r_cone_lip = r_st - (z_st - flare.z_lip) * t                  # where the cone meets the lip's plane
    pts: list[tuple[float, float]] = []
    if below is not None:
        r_foot = flare.r_bore + below
        drop = (r_cone_lip - r_foot) / t                           # how far below the lip the cone reaches r_foot
        if drop > 0.05:
            pts += [(flare.r_bore, flare.z_lip - drop), (r_foot, flare.z_lip - drop)]
        else:
            below = None
    if below is None:
        if r_cone_lip < flare.r_lip + 0.2:
            raise ValueError("nothing to fill at that angle")
        pts += [(flare.r_in, flare.z_lip), (r_cone_lip, flare.z_lip)]
    pts += [(r_st, z_st), (r_st - INSET, z_st)]
    pts += flare.inner_path(z_st)
    if below is not None:
        pts += [(flare.r_in, flare.z_lip), (flare.r_bore, flare.z_lip)]
    return pts


def build_fill(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    flare = _Flare(target)
    tool = flare.revolve(o, _cone_polygon(flare, float(params["angle"]), None))
    return _fuse(o, model.shape, tool)


def build_extend(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    flare = _Flare(target)
    tool = flare.revolve(o, _cone_polygon(flare, float(params["angle"]), float(params["flat"])))
    return _fuse(o, model.shape, tool)


def build_trim(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    flare = _Flare(target)
    _, z_st = flare.station(float(params["angle"]))
    depth = z_st - flare.z_lip + 1.0
    corner = flare.center - flare.axis * 1.0 - BIG * (np.array([1.0, 1.0, 1.0]) - np.abs(flare.axis))
    # The axis is vertical (the rule only lists lips on vertical axes), so an axis-aligned box is the half-space
    tool = o["BRepPrimAPI_MakeBox"](_pnt(o, corner), 2.0 * BIG, 2.0 * BIG, depth + 0.05).Shape()
    return _cut(o, model.shape, tool)


def flare_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    d = target.data
    h = float(d["z_safe"]) - float(d["z_lip"])
    angle = FixParam("angle", "Lead-in angle", 45.0, 30.0, 60.0, 5.0, suffix="°", decimals=2)
    return [
        FixOption("fill", "Fill under the flare",
                  f"A solid ring fills the gap under the first {h:.1f} mm of the skin: a straight cone at the chosen "
                  "angle from the lip's plane up to where the skin reaches that angle itself, meeting it tangent. The "
                  "opening, the inside and the height stay exactly as they are; only the outside of the lip band "
                  "changes, and the lip stands on a wide flat ring.",
                  build_fill, params=[angle], recommended=True,
                  note="Notches or holes cut into the lip band are filled with it."),
        FixOption("extend", "Extend the lip",
                  "The same cone carried on below the lip until it reaches the opening, with a small flat at the "
                  "bottom, so the lip keeps its own radius on the outside and the part grows longer by the drop. The "
                  "opening runs straight down through the extension.",
                  build_extend, params=[angle, FixParam("flat", "Flat at the bottom", 1.5, 0.5, 5.0, 0.5, decimals=2)],
                  note="Adds height. Notches or holes cut into the lip band are filled with it."),
        FixOption("trim", "Trim the lip flat",
                  f"Everything below the point where the skin reaches the chosen angle (the first {h:.1f} mm) comes "
                  "off, so the skin starts at that angle on a flat cut. The simplest change: the part gets shorter and "
                  "the opening wider.",
                  build_trim, params=[angle],
                  note="Removes the lip and whatever is cut into it; the opening grows. On a thin skin the flat cut "
                       "leaves a feather edge on the inside, which check 10 will flag."),
    ]
