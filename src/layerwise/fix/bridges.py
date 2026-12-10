"""Bridge fixes: the options for a flat ceiling that spans too far between two walls (check 02, kind "bridge").

The top of a window through a wall, the roof of a pocket open at the front: a rectangle of flat underside anchored
at both ends, longer than the printer will bridge. Paul's filter housing (10/12/2026) has ninety: openings 41 to
175 mm wide through 2.5 mm walls, most with rounded corners. His sketch of the fix: a corner in each top corner of
the opening, so the slopes print without support and only a short flat is left between them.

Data from the rule: origin (a point on the plate under the ceiling), axis (unit, along the span), across (unit,
across the width), t_lo / t_hi (the walls' faces at the two ends along `axis`), f_lo / f_hi (where the flat ends:
the same, or a corner fillet's radius r_lo / r_hi in from the wall), w_lo / w_hi (the ceiling's two free edges
along `across`), wall_lo / wall_hi (how much of that width each wall covers), z (the underside), floor (the
plate), span (wall to wall), width, drop_lo / drop_hi (how far the wall runs down under each end).

  corners   one FUSE of a prism across the full width: a gusset under each end, leaving the chosen flat in the
            middle. Two numbers: the flat (20 mm is the aim, clean; up to 40 mm prints rough) and the corner's
            angle from the ceiling (45° is the aim: steeper needs more wall, flatter is more of an overhang).
            Recommended.
  peak      the same with no flat: the two slopes meet in the middle, nothing left to bridge.

A corner is as tall as its width times the tangent of its angle and must stand on the wall beside it, so a wide,
low opening cannot take 45° corners down to 20 mm of flat. Paul, same day, on the housing's 175 mm openings that
are 43 mm tall: "it can be up to 45 degrees, it could also be less if there isn't enough space; give the user the
option to change the profile", and nothing may be drawn below the plate. So the defaults fit the opening: 20 mm
and 45° where that fits, else 45° with as little flat as the wall allows up to the 40 mm limit, else 40 mm with
the steepest angle that fits. Where the slope would run past the bottom of the wall (onto the plate) the prism is
cut off level with it.

The lips' lessons apply (lips.py): no tool face lies on an existing face. The prism's back faces sit 0.3 mm inside
the walls, its top 0.3 mm inside the material over the ceiling, and across the flat it only reaches 0.15 mm up, so
the fuse cannot silently do nothing. Its two side faces are flush with the wall's faces, as a lip's free end is.
At a rounded corner the prism simply runs through the fillet to the wall behind it.

Before it is built the wall under each end and the ceiling over each corner are checked over the band the corner
covers (clearance.py): a hole or a slot opening there means the corner is refused.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.fix.base import FixOption, FixParam, Target
from layerwise.fix.bosses import _fuse
from layerwise.fix.holes import _cut, _o, _pnt, _unit
from layerwise.model import LoadedModel
from layerwise.rules.base import PrinterProfile

PROUD = 0.3           # mm the tool runs into the walls and the material over the ceiling
MIN_FLAT = 2.0        # mm: below this the two slopes are a peak, which is its own option
ANGLE_LO, ANGLE_HI = 15.0, 60.0        # the corner's angle from the ceiling, degrees
AIM_DEG = 45.0


class _Bridge:
    """The ceiling's own frame: t along the span, w across, z up; `P(t, w, z)` is a point in model space."""

    def __init__(self, target: Target) -> None:
        d = target.data
        self.origin = np.asarray(d["origin"], dtype=float)
        self.axis = _unit(d["axis"])
        self.across = _unit(d["across"])
        self.t_lo, self.t_hi = float(d["t_lo"]), float(d["t_hi"])
        self.f_lo, self.f_hi = float(d.get("f_lo", self.t_lo)), float(d.get("f_hi", self.t_hi))
        self.r_lo, self.r_hi = float(d.get("r_lo", 0.0)), float(d.get("r_hi", 0.0))
        self.rz_lo, self.rz_hi = float(d.get("rz_lo", self.r_lo)), float(d.get("rz_hi", self.r_hi))
        self.w_lo, self.w_hi = float(d["w_lo"]), float(d["w_hi"])
        self.wall_lo = tuple(float(v) for v in d.get("wall_lo", (self.w_lo, self.w_hi)))
        self.wall_hi = tuple(float(v) for v in d.get("wall_hi", (self.w_lo, self.w_hi)))
        self.z = float(d["z"])
        self.span = self.t_hi - self.t_lo
        self.width = self.w_hi - self.w_lo
        self.drop_lo, self.drop_hi = float(d["drop_lo"]), float(d["drop_hi"])
        self.floor = float(d.get("floor", self.z - max(self.drop_lo, self.drop_hi)))

    def P(self, t: float, w: float, z: float) -> np.ndarray:
        return self.origin + t * self.axis + w * self.across + np.array([0.0, 0.0, z])

    @property
    def room(self) -> float:
        """The tallest corner both walls can carry."""
        return min(self.drop_lo, self.drop_hi)

    def leg(self, flat: float) -> float:
        return (self.span - flat) / 2.0

    def fit_angle(self, flat: float) -> float:
        """The steepest corner (degrees from the ceiling) the walls are tall enough for at this flat."""
        leg = self.leg(flat)
        return 90.0 if leg <= 1e-6 else math.degrees(math.atan2(self.room, leg))

    def ends(self, leg: float, height: float):
        """Each end as (wall t, flat end t, corner tip t, into the wall (-1 or +1), wall bottom z, how far down
        the rounded corner in front of the wall reaches, the wall's share of the width)."""
        return ((self.t_lo, self.f_lo, self.t_lo + leg, -1.0, max(self.z - self.drop_lo, self.floor), self.rz_lo, self.wall_lo),
                (self.t_hi, self.f_hi, self.t_hi - leg, 1.0, max(self.z - self.drop_hi, self.floor), self.rz_hi, self.wall_hi))

    def prism(self, o, poly_tz: list[tuple[float, float]], w0: float | None = None, w1: float | None = None):
        """A straight prism: the (t, z) polygon drawn at w0 and extruded across to w1 (the full width by default)."""
        from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
        w0 = self.w_lo if w0 is None else w0
        w1 = self.w_hi if w1 is None else w1
        wire = o["BRepBuilderAPI_MakeWire"]()
        n = len(poly_tz)
        for i in range(n):
            a, b = poly_tz[i], poly_tz[(i + 1) % n]
            if math.hypot(a[0] - b[0], a[1] - b[1]) < 1e-6:
                continue
            wire.Add(o["BRepBuilderAPI_MakeEdge"](_pnt(o, self.P(a[0], w0, a[1])),
                                                 _pnt(o, self.P(b[0], w0, b[1]))).Edge())
        face = o["BRepBuilderAPI_MakeFace"](wire.Wire(), True).Face()
        v = self.across * (w1 - w0)
        return BRepPrimAPI_MakePrism(face, o["gp_Vec"](float(v[0]), float(v[1]), float(v[2]))).Shape()


def fitted(b: _Bridge, profile: PrinterProfile) -> tuple[float, float]:
    """The flat and the angle to start from: the aim (the clean span, 45°) where the opening is tall enough, else
    45° with as little flat as the walls allow up to the rough limit, else the limit with the steepest angle that
    still stands on the wall."""
    aim, most = float(profile.bridge_ok_mm), float(profile.bridge_limit_mm)
    most = max(min(most, b.span - 4.0), MIN_FLAT)
    aim = min(aim, most)
    if b.fit_angle(aim) >= AIM_DEG:
        return aim, AIM_DEG
    flat45 = b.span - 2.0 * b.room                                    # what 45° corners would leave
    if flat45 <= most:
        return float(min(max(math.ceil(flat45), aim), most)), AIM_DEG
    return most, float(min(max(math.floor(b.fit_angle(most)), ANGLE_LO), AIM_DEG))


def check_clear(model: LoadedModel, b: _Bridge, leg: float, height: float, what: str) -> None:
    """The faces a corner attaches to must be plain over the band it covers: the wall under each end from the
    ceiling (or the foot of its fillet) down to the corner's foot, and the ceiling from where the flat starts out
    to where the slope leaves it. The band over the ceiling also proves there is material above it to fuse into.
    Raises clearance.Blocked."""
    from layerwise.fix import clearance
    up = np.array([0.0, 0.0, 1.0])
    for t_wall, t_flat, t_tip, into, bottom, radius, share in b.ends(leg, height):
        lo_z, hi_z = max(b.z - height, bottom), b.z - radius
        if hi_z - lo_z > 2.0 * clearance.INSET:
            W, Z = clearance.grid((max(share[0], b.w_lo), min(share[1], b.w_hi)), (lo_z, hi_z))
            clearance.check(model, np.array([b.P(t_wall, w, z) for w, z in zip(W, Z)]), into * b.axis, what)
        t0, t1 = min(t_flat, t_tip), max(t_flat, t_tip)
        if (t_tip - t_flat) * -into > 2.0 * clearance.INSET:
            T, W = clearance.grid((t0, t1), (b.w_lo, b.w_hi))
            clearance.check(model, np.array([b.P(t, w, b.z) for t, w in zip(T, W)]), up, what)


def _measure(b: _Bridge, flat: float, angle: float, what: str) -> tuple[float, float, float]:
    """(leg, height, tangent) of a corner, or Blocked when the wall is not tall enough for it."""
    from layerwise.fix.clearance import Blocked
    angle = min(max(float(angle), 1.0), 89.0)
    if flat >= b.span - 1.0:
        raise ValueError(f"the bridge is {b.span:.0f} mm: a {flat:.0f} mm flat leaves no room for a corner")
    leg = b.leg(flat)
    k = math.tan(math.radians(angle))
    height = leg * k
    have = b.f_hi - b.f_lo                                            # the flat as it stands
    if flat > have - 1.0:
        # nothing to add: the corners asked for end where the flat already ends (a bridge that has had its
        # corners). Fusing the same prism on again lays every face on an existing one, which the kernel botches.
        raise Blocked(f"{what} that leaves {flat:.0f} mm of flat adds nothing here: the flat is {have:.0f} mm already. "
                      "Left as it is: ask for less flat, with a lower angle if the wall is short.")
    if height > b.room + 1e-6:
        fits = math.floor(b.fit_angle(flat))
        raise Blocked(f"{what} {leg:.0f} mm wide at {angle:.0f}° would be {height:.0f} mm tall and the wall under the "
                      f"bridge runs only {b.room:.0f} mm down. Left as it is: "
                      + (f"lower the angle to {fits:.0f}° or less" if fits >= ANGLE_LO else "it needs a rib or support")
                      + (", or leave more flat in the middle." if fits >= ANGLE_LO and flat >= MIN_FLAT else "."))
    return leg, height, k


def _profile(b: _Bridge, flat: float, leg: float, k: float) -> list[tuple[float, float]]:
    """The tool's outline in (t, z): the two corners joined through the material over the ceiling, each foot cut
    off level with the bottom of its wall where the slope would run past it."""
    z = b.z

    def foot(t_wall: float, into: float, bottom: float) -> list[tuple[float, float]]:
        back = t_wall + into * PROUD
        z_f = z - (leg + PROUD) * k                                   # where the slope reaches the tool's back face
        if z_f >= bottom:
            return [(back, z_f)]
        t_x = t_wall - into * (leg - (z - bottom) / k)                # where the slope reaches the wall's bottom
        return [(t_x, bottom), (back, bottom)]

    (tl, _, _, il, bl, _, _), (th, _, _, ih, bh, _, _) = b.ends(leg, leg * k)
    lo, hi = foot(tl, il, bl), foot(th, ih, bh)
    top = [(tl - PROUD, z + PROUD), (th + PROUD, z + PROUD)]
    if flat < MIN_FLAT:
        inner = [((tl + th) / 2.0, z)]                                # the slopes meet on the ceiling: a peak
    else:
        lift = PROUD / 2.0                                            # across the flat the tool only skims the ceiling
        inner = [(th - leg - lift / k, z + lift), (tl + leg + lift / k, z + lift)]
    return top + list(reversed(hi)) + inner + lo


def _build(model: LoadedModel, target: Target, flat: float, angle: float, what: str) -> object:
    o = _o()
    b = _Bridge(target)
    flat = max(float(flat), 0.0)
    leg, height, k = _measure(b, flat, angle, what)
    check_clear(model, b, leg, height, what)
    tool = b.prism(o, _profile(b, flat, leg, k))
    # Where a wall takes only part of the width (a post half the wall's thickness, a wall thinner than the strip
    # over it) there is air beside it behind the wall's face: the tool's 0.3 mm of overlap would stand out there
    # as a ledge thinner than a printed line. Trim the tool back to the wall's own face over that part.
    lo_z, hi_z = b.z - height - 2.0 * PROUD - 1.0, b.z + PROUD + 1.0
    for t_wall, _, _, into, _, _, share in b.ends(leg, height):
        t0, t1 = sorted((t_wall, t_wall + into * (PROUD + 1.0)))
        box = [(t0, lo_z), (t1, lo_z), (t1, hi_z), (t0, hi_z)]
        for w0, w1 in ((b.w_lo - 1.0, share[0]), (share[1], b.w_hi + 1.0)):
            if w1 - w0 > 1.0 + 0.05:                                  # the wall stops short of this edge of the strip
                tool = _cut(o, tool, b.prism(o, box, w0, w1))
    return _fuse(o, model.shape, tool)


def outline(target: Target, option_id: str, params: dict) -> np.ndarray:
    """The two corners as line segments (k, 2, 3), drawn on both faces of the wall, for the wizard to lay over the
    preview: the new material sits in front of other walls of the same colour, where the solid alone does not
    show it (the filter housing, 10/12/2026). Paul's sketch of the fix is exactly these triangles. A corner that
    is too tall for its wall is drawn cut off at the wall's bottom, never below the plate."""
    b = _Bridge(target)
    flat = 0.0 if option_id == "peak" else max(float(params.get("flat", MIN_FLAT)), MIN_FLAT)
    angle = min(max(float(params.get("angle", AIM_DEG)), 1.0), 89.0)
    leg = max(b.leg(flat), 0.0)
    k = math.tan(math.radians(angle))
    segs = []
    for t_wall, _, t_tip, into, bottom, _, _ in b.ends(leg, leg * k):
        z_f = b.z - leg * k
        if z_f >= bottom:
            loop = [(t_wall, b.z), (t_tip, b.z), (t_wall, z_f)]
        else:
            loop = [(t_wall, b.z), (t_tip, b.z), (t_wall - into * (leg - (b.z - bottom) / k), bottom), (t_wall, bottom)]
        for w in (b.w_lo, b.w_hi):
            pts = [b.P(t, w, z) for t, z in loop]
            segs += [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
        segs += [(b.P(t, b.w_lo, z), b.P(t, b.w_hi, z)) for t, z in loop[1:]]      # the slope's edges across the width
    return np.array(segs, dtype=float)


def build_corners(model: LoadedModel, target: Target, params: dict) -> object:
    return _build(model, target, max(float(params["flat"]), MIN_FLAT), float(params.get("angle", AIM_DEG)), "A corner")


def build_peak(model: LoadedModel, target: Target, params: dict) -> object:
    return _build(model, target, 0.0, float(params.get("angle", AIM_DEG)), "A peak")


def bridge_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    from layerwise.rules.r01_overhang import thresholds
    b = _Bridge(target)
    ok, limit = float(profile.bridge_ok_mm), float(profile.bridge_limit_mm)
    safe, fail = thresholds(profile)                                  # overhang from vertical: clean to, rough to
    flat, angle = fitted(b, profile)
    leg = b.leg(flat)
    height = leg * math.tan(math.radians(angle))
    most = max(min(limit, b.span - 4.0), MIN_FLAT)
    peak = float(min(max(math.floor(b.fit_angle(0.0)), ANGLE_LO), AIM_DEG))
    slopes = (f"A corner flatter than {90.0 - safe:.0f}° is an overhang check 01 marks amber, flatter than "
              f"{90.0 - fail:.0f}° red.")
    if flat <= ok and angle >= AIM_DEG:
        fit = "There is room for 45° here."
    else:
        fit = (f"The wall under this bridge runs only {b.room:.0f} mm down, so these start at {flat:.0f} mm of flat "
               f"and {angle:.0f}°: change either to suit.")
    return [
        FixOption("corners", "Corners",
                  f"A corner goes under each end of this bridge ({b.span:.0f} mm from wall to wall), across its full {b.width:.1f} mm "
                  f"width, so only the flat left in the middle is bridged: clean up to {ok:.0f} mm, rough up to "
                  f"{limit:.0f} mm. 45° is the angle to aim for; a flatter corner needs less wall under it. As set, each "
                  f"corner is {leg:.1f} mm wide and {height:.1f} mm tall. {fit}",
                  build_corners,
                  params=[FixParam("flat", "Flat left", flat, MIN_FLAT, most, 1.0),
                          FixParam("angle", "Angle", angle, ANGLE_LO, ANGLE_HI, 1.0, suffix="°")],
                  recommended=True, note=slopes, fitted=True),
        FixOption("peak", "Peak",
                  f"The two slopes meet in the middle, so nothing is left to bridge. At {peak:.0f}° the peak is "
                  f"{b.span / 2.0 * math.tan(math.radians(peak)):.1f} mm tall; the wall under this bridge runs "
                  f"{b.room:.0f} mm down.",
                  build_peak, params=[FixParam("angle", "Angle", peak, ANGLE_LO, ANGLE_HI, 1.0, suffix="°")],
                  note=slopes, fitted=True),
    ]
