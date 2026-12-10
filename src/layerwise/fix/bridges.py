"""Bridge fixes: the options for a flat ceiling that spans too far between two walls (check 02, kind "bridge").

The top of a window through a wall, the roof of a pocket open at the front: a rectangle of flat underside anchored
at both ends, longer than the printer will bridge. Paul's filter housing (10/12/2026) has dozens: openings 39 to
175 mm wide through 2.5 mm walls. His sketch of the fix: a 45° corner in each top corner of the opening, so the
slopes print without support and only a short flat is left between them.

Data from the rule: origin (a point on the plate under the ceiling), axis (unit, along the span), across (unit,
across the width), t_lo / t_hi (the wall faces at the two ends along `axis`), w_lo / w_hi (the ceiling's two free
edges along `across`), z (the underside), span, width, drop_lo / drop_hi (how far the wall runs down under each end).

  corners   one FUSE of a prism across the full width: a 45° gusset under each end, leaving the chosen flat in the
            middle (15 mm by default, inside the 20 mm a bridge prints cleanly). Recommended.
  peak      the same with no flat: the two slopes meet in the middle, a pointed arch with nothing left to bridge.
            Needs half the span in height.

The lips' lessons apply (lips.py): no tool face lies on an existing face. The prism's back faces sit 0.3 mm inside
the walls, its top 0.3 mm inside the material over the ceiling, and across the flat it only reaches 0.15 mm up, so
the fuse cannot silently do nothing. Its two side faces are flush with the wall's faces, as a lip's free end is.

Before it is built the wall under each end and the ceiling over each corner are checked over the band the corner
covers (clearance.py): a hole or a slot opening there means the corner is refused. So is a corner taller than the
wall under it (a wide, low opening): the bridge is left as it is, for a rib or for the slicer's support.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.fix.base import FixOption, FixParam, Target
from layerwise.fix.bosses import _fuse
from layerwise.fix.holes import _o, _pnt, _unit
from layerwise.model import LoadedModel
from layerwise.rules.base import PrinterProfile

PROUD = 0.3           # mm the tool runs into the walls and the material over the ceiling
MARGIN = 0.5          # mm of wall that must remain below a corner's foot
MIN_FLAT = 2.0        # mm: below this the two slopes are a peak, which is its own option
LEFT = "Left as it is: add a rib under it, or let the slicer support this one."


class _Bridge:
    """The ceiling's own frame: t along the span, w across, z up; `P(t, w, z)` is a point in model space."""

    def __init__(self, target: Target) -> None:
        d = target.data
        self.origin = np.asarray(d["origin"], dtype=float)
        self.axis = _unit(d["axis"])
        self.across = _unit(d["across"])
        self.t_lo, self.t_hi = float(d["t_lo"]), float(d["t_hi"])
        self.w_lo, self.w_hi = float(d["w_lo"]), float(d["w_hi"])
        self.z = float(d["z"])
        self.span = self.t_hi - self.t_lo
        self.width = self.w_hi - self.w_lo
        self.drop_lo, self.drop_hi = float(d["drop_lo"]), float(d["drop_hi"])

    def P(self, t: float, w: float, z: float) -> np.ndarray:
        return self.origin + t * self.axis + w * self.across + np.array([0.0, 0.0, z])

    @property
    def room(self) -> float:
        """The tallest corner both walls can carry."""
        return min(self.drop_lo, self.drop_hi) - MARGIN

    def prism(self, o, poly_tz: list[tuple[float, float]]):
        """A straight prism: the (t, z) polygon drawn on one free edge and extruded across the width."""
        from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
        wire = o["BRepBuilderAPI_MakeWire"]()
        n = len(poly_tz)
        for i in range(n):
            a, b = poly_tz[i], poly_tz[(i + 1) % n]
            wire.Add(o["BRepBuilderAPI_MakeEdge"](_pnt(o, self.P(a[0], self.w_lo, a[1])),
                                                 _pnt(o, self.P(b[0], self.w_lo, b[1]))).Edge())
        face = o["BRepBuilderAPI_MakeFace"](wire.Wire(), True).Face()
        v = self.across * self.width
        return BRepPrimAPI_MakePrism(face, o["gp_Vec"](float(v[0]), float(v[1]), float(v[2]))).Shape()


def least_flat(b: _Bridge) -> float:
    """The shortest flat the walls leave room for: 0 when a full peak fits."""
    return max(b.span - 2.0 * b.room, 0.0)


def check_clear(model: LoadedModel, b: _Bridge, leg: float, what: str) -> None:
    """The faces a corner attaches to must be plain over the band it covers: the wall under each end from the
    ceiling down to the corner's foot, and the ceiling from each wall out to where the slope leaves it. The band
    over the ceiling also proves there is material above it to fuse into. Raises clearance.Blocked."""
    from layerwise.fix import clearance
    up = np.array([0.0, 0.0, 1.0])
    for t_wall, inward, t0, t1 in ((b.t_lo, -b.axis, b.t_lo, b.t_lo + leg), (b.t_hi, b.axis, b.t_hi - leg, b.t_hi)):
        W, Z = clearance.grid((b.w_lo, b.w_hi), (b.z - leg, b.z))
        clearance.check(model, np.array([b.P(t_wall, w, z) for w, z in zip(W, Z)]), inward, what)
        T, W = clearance.grid((t0, t1), (b.w_lo, b.w_hi))
        clearance.check(model, np.array([b.P(t, w, b.z) for t, w in zip(T, W)]), up, what)


def _build(model: LoadedModel, target: Target, flat: float, what: str) -> object:
    from layerwise.fix.clearance import Blocked
    o = _o()
    b = _Bridge(target)
    flat = max(float(flat), 0.0)
    if flat >= b.span - 1.0:
        raise ValueError(f"the bridge is {b.span:.0f} mm: a {flat:.0f} mm flat leaves no room for a corner")
    leg = (b.span - flat) / 2.0                                       # a corner's width along the bridge, and its height
    if leg > b.room:
        short = min(b.drop_lo, b.drop_hi)
        raise Blocked(f"{what} here would be {leg:.0f} mm tall and the wall under the bridge runs only {short:.0f} mm "
                      f"down, so the opening is too low for it. {LEFT}")
    check_clear(model, b, leg, what)
    z, back_lo, back_hi, foot = b.z, b.t_lo - PROUD, b.t_hi + PROUD, b.z - leg - PROUD
    if flat < MIN_FLAT:
        mid = (b.t_lo + b.t_hi) / 2.0                                 # the slopes meet on the ceiling: a peak
        poly = [(back_lo, z + PROUD), (back_hi, z + PROUD), (back_hi, foot), (mid, z), (back_lo, foot)]
    else:
        lift = PROUD / 2.0                                            # across the flat the tool only skims the ceiling
        poly = [(back_lo, z + PROUD), (back_hi, z + PROUD), (back_hi, foot),
                (b.t_hi - leg - lift, z + lift), (b.t_lo + leg + lift, z + lift), (back_lo, foot)]
    return _fuse(o, model.shape, b.prism(o, poly))


def outline(target: Target, option_id: str, params: dict) -> np.ndarray:
    """The two corners as line segments (k, 2, 3), drawn on both faces of the wall, for the wizard to lay over the
    preview: the new material sits in front of other walls of the same colour, where the solid alone does not
    show it (the filter housing, 10/12/2026). Paul's sketch of the fix is exactly these triangles."""
    b = _Bridge(target)
    flat = 0.0 if option_id == "peak" else max(float(params.get("flat", MIN_FLAT)), MIN_FLAT)
    leg = max((b.span - flat) / 2.0, 0.0)
    segs = []
    for w in (b.w_lo, b.w_hi):
        for t_wall, t_in in ((b.t_lo, b.t_lo + leg), (b.t_hi, b.t_hi - leg)):
            top, tip, foot = b.P(t_wall, w, b.z), b.P(t_in, w, b.z), b.P(t_wall, w, b.z - leg)
            segs += [(top, tip), (tip, foot), (foot, top)]
    for t_wall, t_in in ((b.t_lo, b.t_lo + leg), (b.t_hi, b.t_hi - leg)):          # the slope's edges across the width
        segs += [(b.P(t_in, b.w_lo, b.z), b.P(t_in, b.w_hi, b.z)),
                 (b.P(t_wall, b.w_lo, b.z - leg), b.P(t_wall, b.w_hi, b.z - leg))]
    return np.array(segs, dtype=float)


def build_corners(model: LoadedModel, target: Target, params: dict) -> object:
    return _build(model, target, max(float(params["flat"]), MIN_FLAT), "A 45° corner")


def build_peak(model: LoadedModel, target: Target, params: dict) -> object:
    return _build(model, target, 0.0, "A 45° peak")


def bridge_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    b = _Bridge(target)
    limit = float(profile.bridge_ok_mm)
    least = least_flat(b)
    # 15 mm of flat by default, inside the clean limit; a little more when that is all the walls leave room for
    default = min(max(15.0, math.ceil(least)), limit) if least <= limit else 15.0
    leg = (b.span - default) / 2.0
    short = min(b.drop_lo, b.drop_hi)
    return [
        FixOption("corners", "45° corners",
                  f"A 45° corner goes under each end of this {b.span:.0f} mm bridge, across its full {b.width:.1f} mm "
                  f"width, so the slopes print without support and only the flat left in the middle is bridged. At "
                  f"{default:.0f} mm of flat each corner is {leg:.1f} mm wide and {leg:.1f} mm tall. The walls and the "
                  "top of the opening stay where they are.",
                  build_corners, params=[FixParam("flat", "Flat left in the middle", default, MIN_FLAT, limit, 1.0)],
                  recommended=True,
                  note=("" if least <= limit else
                        f"The wall under this bridge runs only {short:.0f} mm down: corners that fit would still leave "
                        f"{least:.0f} mm to bridge. It needs a rib, or support.")),
        FixOption("peak", "45° peak",
                  f"The two slopes meet in the middle: a pointed top {b.span / 2.0:.1f} mm tall with nothing left to "
                  "bridge. The strongest answer when the opening can lose that much of its top.",
                  build_peak,
                  note=("" if b.span / 2.0 <= b.room else
                        f"A peak here is {b.span / 2.0:.0f} mm tall and the wall under the bridge runs only {short:.0f} mm "
                        "down.")),
    ]
