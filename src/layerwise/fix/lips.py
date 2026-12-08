"""Lip fixes: the options for a flat strip hanging out sideways from a wall (check 02, kind "lip").

A wall that turns outward at its top into a horizontal lip, a flange along a rim, the overhanging part of a wall
that is thicker above than below: a narrow flat underside anchored along its whole inner edge by the wall under
it, often closed at both ends by a buttress or a corner, free along its outer edge. Printed like this it is a
cantilever of its own width. Paul's second real part (an 800 x 600 moulding panel, 07/12/2026) has sixteen of them
round its perimeter wall: 8 mm out, 4 mm thick, between buttresses.

Data from the rule: origin (a point on the plate under the strip), axis (unit, along the lip's length), out (unit,
across it, from the wall outward), s_in / s_out (the wall's face and the lip's outer face along `out`), t_lo / t_hi
(the ends along `axis`), lo_anchored / hi_anchored (whether each end meets material), z (the underside), z_top
(the top of the lip's outer face), width, wall_drop (how far the wall runs down under the inner edge).

  chamfer_under   one FUSE of a triangular prism under the lip, running its full length: the slanted face goes from
                  the lip's outer bottom edge down to the wall at the chosen angle (45° by default, the rule's own
                  limit), so the overhang becomes a chamfer that prints without support. The outside form above
                  the underside, the top of the lip and the wall below the chamfer are untouched. Recommended.
  trim_lip        one CUT that takes the lip off flush with the wall. The simplest change and the biggest: the
                  outer face moves in by the lip's width.

Lessons from the cowl's ring chamfer apply (fillets.py): the prism's slanted face runs 0.3 mm past the wall and
its third vertex sits inside the wall and the lip, so no tool face lies on an existing face and the fuse cannot
silently do nothing; where an end meets a buttress the prism runs 0.3 mm into it.

Before the wedge is built the wall under the lip and the lip's underside are checked over the band the wedge
would cover (clearance.py): a hole, a slot or a pocket opening there means the chamfer is refused and the lip is
left for support (Paul, 08/12/2026, the tutorial bracket's lip over the wall's hole, slot and boss bore).
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.fix.base import FixOption, FixParam, Target
from layerwise.fix.bosses import _fuse
from layerwise.fix.holes import _cut, _o, _pnt, _unit
from layerwise.model import LoadedModel
from layerwise.rules.base import PrinterProfile

PROUD = 0.3           # mm the tool runs past the faces it meets (a leg ending ON a face left a sliver on the cowl)
MARGIN = 0.5          # mm of wall that must remain below the chamfer's foot
BEYOND = 1.0          # mm the trim tool reaches past a free end and past the outer face


class _Lip:
    """The strip's own frame: s across (out of the wall), t along, z up; `P(s, t, z)` is a point in model space."""

    def __init__(self, target: Target) -> None:
        d = target.data
        self.origin = np.asarray(d["origin"], dtype=float)
        self.axis = _unit(d["axis"])
        self.out = _unit(d["out"])
        self.s_in, self.s_out = float(d["s_in"]), float(d["s_out"])
        self.t_lo, self.t_hi = float(d["t_lo"]), float(d["t_hi"])
        self.lo_anchored, self.hi_anchored = bool(d["lo_anchored"]), bool(d["hi_anchored"])
        self.z, self.z_top = float(d["z"]), float(d["z_top"])
        self.width = float(d["width"])
        self.wall_drop = float(d["wall_drop"])

    def P(self, s: float, t: float, z: float) -> np.ndarray:
        return self.origin + s * self.out + t * self.axis + np.array([0.0, 0.0, z])

    def prism(self, o, poly_sz: list[tuple[float, float]], t0: float, t1: float):
        """A straight prism: the (s, z) polygon drawn at t0 and extruded along the lip to t1."""
        from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
        wire = o["BRepBuilderAPI_MakeWire"]()
        n = len(poly_sz)
        for i in range(n):
            a, b = poly_sz[i], poly_sz[(i + 1) % n]
            if math.hypot(a[0] - b[0], a[1] - b[1]) < 1e-6:
                continue
            wire.Add(o["BRepBuilderAPI_MakeEdge"](_pnt(o, self.P(a[0], t0, a[1])), _pnt(o, self.P(b[0], t0, b[1]))).Edge())
        face = o["BRepBuilderAPI_MakeFace"](wire.Wire(), True).Face()
        v = self.axis * (t1 - t0)
        return BRepPrimAPI_MakePrism(face, o["gp_Vec"](float(v[0]), float(v[1]), float(v[2]))).Shape()

    def ends(self, into: float, beyond: float) -> tuple[float, float]:
        """Where a tool starts and stops along the lip: `into` a buttress at an anchored end, `beyond` a free one."""
        return (self.t_lo - (into if self.lo_anchored else beyond), self.t_hi + (into if self.hi_anchored else beyond))


def max_angle(lip: _Lip) -> float:
    """The steepest chamfer (degrees from horizontal) the wall under the lip is tall enough for."""
    room = lip.wall_drop - MARGIN
    if room <= 0.0:
        return 0.0
    return math.degrees(math.atan2(room, lip.width))


def check_clear(model: LoadedModel, lip: _Lip, drop: float) -> None:
    """Both faces the wedge attaches to must be plain over the band it covers: the wall from the lip's underside
    down to the chamfer's foot, and the underside from the wall out to the lip's edge. Raises clearance.Blocked."""
    from layerwise.fix import clearance
    T, Z = clearance.grid((lip.t_lo, lip.t_hi), (lip.z - drop, lip.z))
    wall = np.array([lip.P(lip.s_in, t, z) for t, z in zip(T, Z)])
    clearance.check(model, wall, -lip.out, "A chamfer underneath")
    T, S = clearance.grid((lip.t_lo, lip.t_hi), (lip.s_in, lip.s_out))
    under = np.array([lip.P(s, t, lip.z) for t, s in zip(T, S)])
    clearance.check(model, under, np.array([0.0, 0.0, 1.0]), "A chamfer underneath")


def build_chamfer(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    lip = _Lip(target)
    angle = float(params["angle"])
    drop = lip.width * math.tan(math.radians(angle))                 # where the slanted face meets the wall
    check_clear(model, lip, drop)
    if drop + MARGIN > lip.wall_drop:
        fits = max_angle(lip)
        if fits < 30.0:
            raise ValueError(f"the wall under the lip runs only {lip.wall_drop:.1f} mm down, too short for a chamfer")
        raise ValueError(f"a chamfer at {angle:.0f}° needs {drop:.1f} mm of wall under the lip and there is "
                         f"{lip.wall_drop:.1f} mm; up to about {math.floor(fits):.0f}° fits")
    if lip.z_top - lip.z < PROUD + 0.1:
        raise ValueError("the lip is too thin to fuse into")
    # The slanted face passes through the lip's outer bottom edge at the chosen angle and runs PROUD past the wall;
    # the other two vertices sit inside the wall and inside the lip.
    s_back = lip.s_in - PROUD
    poly = [(lip.s_out, lip.z),
            (s_back, lip.z + PROUD),
            (s_back, lip.z - (lip.width + PROUD) * math.tan(math.radians(angle)))]
    t0, t1 = lip.ends(PROUD, 0.0)
    tool = lip.prism(o, poly, t0, t1)
    return _fuse(o, model.shape, tool)


def build_trim(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    lip = _Lip(target)
    poly = [(lip.s_in, lip.z - BEYOND), (lip.s_out + BEYOND, lip.z - BEYOND),
            (lip.s_out + BEYOND, lip.z_top + BEYOND), (lip.s_in, lip.z_top + BEYOND)]
    t0, t1 = lip.ends(0.0, BEYOND)
    tool = lip.prism(o, poly, t0, t1)
    return _cut(o, model.shape, tool)


def lip_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    lip = _Lip(target)
    fits = max_angle(lip)
    top = min(70.0, math.floor(fits)) if fits >= 45.0 else 70.0
    angle = FixParam("angle", "Chamfer angle", 45.0, 45.0, max(45.0, top), 5.0, suffix="°", decimals=2)
    drop45 = lip.width
    return [
        FixOption("chamfer_under", "Chamfer underneath",
                  f"A wedge fills the corner under the lip along its whole {lip.t_hi - lip.t_lo:.0f} mm: a flat face "
                  f"from the lip's outer edge down to the wall at the chosen angle (45° needs {drop45:.1f} mm of wall, "
                  "steeper needs more), so the overhang prints as a chamfer with no support. The lip's top, its outer "
                  "face and the wall below the chamfer stay exactly as they are.",
                  build_chamfer, params=[angle], recommended=True,
                  note=("" if fits >= 45.0 else
                        f"The wall under this lip runs only {lip.wall_drop:.1f} mm down; a 45° chamfer will not fit.")),
        FixOption("trim_lip", "Trim the lip flush",
                  f"The lip comes off flush with the wall under it, so the outer face moves in by {lip.width:.1f} mm "
                  "along this stretch. The simplest change and the biggest.",
                  build_trim,
                  note="Removes the lip. If it locates, seals or clips against something, keep it and chamfer instead."),
    ]
