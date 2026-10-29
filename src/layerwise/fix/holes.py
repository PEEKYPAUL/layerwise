"""Hole fixes: the options for checks 06 (horizontal holes) and 07 (floating holes).

Every option here is a boolean CUT of a simple tool from the solid: material is only ever removed, the other
features never move, and the kernel does these reliably on any solid. Tools are made a hair (0.02 mm) proud of
the surfaces they replace so the kernel never has to resolve two coincident faces.

Horizontal hole (06): data = axis, center, radius, length (from the Cylinder the rule measured).
  oversize   cut the hole d larger in diameter, for the sag at the crown
  teardrop   re-cut with a 45° apex on top, self-supporting
  diamond    apex top and bottom, for a bolt that passes through
Floating hole (07): data = center (x, y, shoulder z), bore_r, hole_r, the bore opening downwards.
  steps      Paul's fix: a one-layer slot across the bore, then a one-layer square, so the round hole lands
             on bridged layers (what tests/models/Sample Test Part had modelled by hand)
  countersink  replace the flat shoulder with a 45° cone from the bore up to the hole: nothing to bridge
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.fix.base import FixOption, FixParam, Target
from layerwise.model import LoadedModel
from layerwise.rules.base import PrinterProfile

PROUD = 0.02          # mm a tool stands proud of the face it replaces
SLOT_PROUD = 0.05     # the slot tool's margin: on an imported solid (Paul's cowl, 29/10/2026) a cut whose faces ran
                      # 0.02 mm from the slot's flat sides came back silently unchanged; 0.05 takes every time
OPEN_MARGIN = 1.0     # mm a tool runs past an open end of a hole so no skin is left


def _o():
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec
    return locals()


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    return v / max(float(np.linalg.norm(v)), 1e-12)


def _cut(o, shape, tool):
    op = o["BRepAlgoAPI_Cut"](shape, tool)
    if not op.IsDone():
        raise ValueError("boolean cut failed")
    return op.Shape()


def _common(o, a, b):
    op = o["BRepAlgoAPI_Common"](a, b)
    if not op.IsDone():
        raise ValueError("boolean intersection failed")
    return op.Shape()


def _pnt(o, p) -> "gp_Pnt":
    return o["gp_Pnt"](float(p[0]), float(p[1]), float(p[2]))


def _dir(o, d) -> "gp_Dir":
    d = _unit(d)
    return o["gp_Dir"](float(d[0]), float(d[1]), float(d[2]))


# ---- horizontal holes (06) ---------------------------------------------------------------------

class _Hole:
    """The hole's axis frame plus how far each end is open (so a tool can run past it)."""

    def __init__(self, model: LoadedModel, target: Target) -> None:
        data = target.data
        self.axis = _unit(data["axis"])
        self.center = np.asarray(data["center"], dtype=float)
        self.radius = float(data["radius"])
        self.length = float(data["length"])
        mesh = model.mesh
        # The rule's centre comes from triangle centres and its length from vertices, which can leave the tool a
        # millimetre short at one end (a sliver of round hole survives). Take the extent from the hole's own
        # triangles instead, keeping only the rule's axis foot.
        tris = target.finding.triangles
        if tris is not None and len(tris):
            proj = mesh.vertices[np.unique(mesh.faces[np.asarray(tris, dtype=np.int64)])] @ self.axis
            lo, hi = float(proj.min()), float(proj.max())
            foot = self.center - float(self.center @ self.axis) * self.axis
            self.center = foot + self.axis * (lo + hi) / 2.0
            self.length = hi - lo
        self.ext = [OPEN_MARGIN, OPEN_MARGIN]
        if mesh.is_watertight:
            for i, sign in enumerate((-1.0, 1.0)):
                probe = self.center + sign * self.axis * (self.length / 2 + 0.5)
                try:
                    inside = bool(mesh.contains(probe[None, :])[0])
                except Exception:
                    inside = False
                if inside:                           # a blind end: stop exactly where the hole stops
                    self.ext[i] = 0.0
        # In-plane frame: v = as close to "up" as the axis allows, u completes it
        up = np.array([0.0, 0.0, 1.0])
        v = up - float(up @ self.axis) * self.axis
        if np.linalg.norm(v) < 1e-6:
            v = np.array([1.0, 0.0, 0.0]) - float(self.axis[0]) * self.axis
        self.v = _unit(v)
        self.u = _unit(np.cross(self.v, self.axis))

    @property
    def start(self) -> np.ndarray:
        return self.center - self.axis * (self.length / 2 + self.ext[0])

    @property
    def run(self) -> float:
        return self.length + self.ext[0] + self.ext[1]

    def at(self, a: float, b: float) -> np.ndarray:
        """A point of the profile plane at the start of the hole: a along u, b along v (up)."""
        return self.start + a * self.u + b * self.v


def _profile_prism(o, hole: _Hole, pts2d: list, arcs: set[int]):
    """A prism along the hole from a closed profile. pts2d is the loop of (a, b) points; an index in `arcs`
    means the segment from that point to the next is an arc through the circle (the midpoint is supplied as
    a third element of the tuple)."""
    wire = o["BRepBuilderAPI_MakeWire"]()
    n = len(pts2d)
    for i in range(n):
        p = pts2d[i]
        q = pts2d[(i + 1) % n]
        if i in arcs:
            mid = p[2]
            arc = o["GC_MakeArcOfCircle"](_pnt(o, hole.at(*p[:2])), _pnt(o, hole.at(*mid)), _pnt(o, hole.at(*q[:2]))).Value()
            edge = o["BRepBuilderAPI_MakeEdge"](arc).Edge()
        else:
            edge = o["BRepBuilderAPI_MakeEdge"](_pnt(o, hole.at(*p[:2])), _pnt(o, hole.at(*q[:2]))).Edge()
        wire.Add(edge)
    face = o["BRepBuilderAPI_MakeFace"](wire.Wire(), True).Face()
    vec = hole.axis * hole.run
    return o["BRepPrimAPI_MakePrism"](face, o["gp_Vec"](float(vec[0]), float(vec[1]), float(vec[2]))).Shape()


def build_oversize(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    hole = _Hole(model, target)
    r = hole.radius + float(params["extra"]) / 2.0
    ax = o["gp_Ax2"](_pnt(o, hole.start), _dir(o, hole.axis))
    tool = o["BRepPrimAPI_MakeCylinder"](ax, r, hole.run).Shape()
    return _cut(o, model.shape, tool)


def build_teardrop(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    hole = _Hole(model, target)
    r = hole.radius + PROUD
    s = r / math.sqrt(2.0)
    # Tangent points at 45° either side of the top, apex straight above the centre
    pts = [(s, s, (0.0, -r)), (-s, s), (0.0, r * math.sqrt(2.0))]
    return _cut(o, model.shape, _profile_prism(o, hole, pts, arcs={0}))


def build_diamond(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    hole = _Hole(model, target)
    r = hole.radius + PROUD
    s = r / math.sqrt(2.0)
    a = r * math.sqrt(2.0)
    pts = [(0.0, a), (s, s, (r, 0.0)), (s, -s), (0.0, -a), (-s, -s, (-r, 0.0)), (-s, s)]
    return _cut(o, model.shape, _profile_prism(o, hole, pts, arcs={1, 4}))


# ---- horizontal slots (06) ---------------------------------------------------------------------

class _Slot(_Hole):
    """A slot's frame: the hole's, plus where the second arc centre lies in the profile plane."""

    def __init__(self, model: LoadedModel, target: Target) -> None:
        super().__init__(model, target)
        across = _unit(target.data["across"])
        self.spacing = float(target.data["spacing"])
        self.e = (float(across @ self.u), float(across @ self.v))       # unit, from arc 1 to arc 2, in (u, v)

    def centres(self) -> list[tuple[float, float]]:
        h = self.spacing / 2.0
        return [(-h * self.e[0], -h * self.e[1]), (h * self.e[0], h * self.e[1])]


def _add(p, q, k=1.0):
    return (p[0] + k * q[0], p[1] + k * q[1])


def build_slot_teardrop(model: LoadedModel, target: Target, params: dict) -> object:
    """Re-cut the whole slot a hair proud with its crowns roofed: a sideways slot gets a 45° slope from each arc's
    45° point up to its flat top (a short bridge, which stays); an upright slot gets the classic apex over its top
    arc. One prism of one profile, like the hole's teardrop, so the slopes leave the arcs tangent and the kernel
    never has to trim a plane against a cylinder it almost touches. A slot tilted off level is roofed in its own
    frame, near enough for a few degrees."""
    o = _o()
    slot = _Slot(model, target)
    r = slot.radius + SLOT_PROUD
    s = r / math.sqrt(2.0)
    c1, c2 = slot.centres()
    e = slot.e                                                             # from arc 1 to arc 2
    n = (-e[1], e[0])                                                      # across the slot
    if n[1] < 0:
        n = (-n[0], -n[1])                                                 # pointing up
    if abs(e[1]) < 0.5:
        # Sideways: arc 1 bulges along -e, arc 2 along +e, the top side is +n
        q = (e[0] + n[0], e[1] + n[1])                                     # the 45° direction between +e and +n
        p45l = _add(_add(c1, e, -s), n, s)                                 # arc 1's 45° point (outer-top)
        p45r = _add(_add(c2, e, s), n, s)
        hitl = _add(p45l, q, r - s)                                        # up the 45° slope to the top side
        hitr = _add(p45r, (-e[0] + n[0], -e[1] + n[1]), r - s)
        botl, botr = _add(c1, n, -r), _add(c2, n, -r)
        pts = [(botl[0], botl[1], _add(c1, e, -r)), p45l, hitl, hitr, (p45r[0], p45r[1], _add(c2, e, r)), botr]
        return _cut(o, model.shape, _profile_prism(o, slot, pts, arcs={0, 4}))
    # Upright: the top arc gets an apex; the sides and the bottom arc stay as they are
    ct, cb = (c2, c1) if e[1] > 0 else (c1, c2)
    up = (ct[0] - cb[0], ct[1] - cb[1])
    L = math.hypot(*up)
    up = (up[0] / L, up[1] / L)
    left = (-up[1], up[0])
    if left[0] > 0:
        left = (-left[0], -left[1])
    right = (-left[0], -left[1])
    p45l, p45r = _add(ct, (-s, s)), _add(ct, (s, s))
    apex = _add(ct, (0.0, r * math.sqrt(2.0)))
    tl, tr = _add(ct, left, r), _add(ct, right, r)                         # where the straight sides meet the top arc
    bl, br = _add(cb, left, r), _add(cb, right, r)

    def mid(c, a, b):
        d = (a[0] + b[0] - 2 * c[0], a[1] + b[1] - 2 * c[1])
        k = math.hypot(*d)
        return _add(c, (d[0] / k, d[1] / k), r)

    pts = [(p45l[0], p45l[1], mid(ct, p45l, tl)), tl, (bl[0], bl[1], _add(cb, up, -r)), br,
           (tr[0], tr[1], mid(ct, tr, p45r)), p45r, apex]
    return _cut(o, model.shape, _profile_prism(o, slot, pts, arcs={0, 2, 4}))


def build_slot_oversize(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    slot = _Slot(model, target)
    r = slot.radius + float(params["extra"]) / 2.0
    (a_u, a_v), (b_u, b_v) = slot.centres()
    eu, ev = slot.e
    nu, nv = -ev, eu                                                       # across the slot's width
    pts = [(a_u + r * nu, a_v + r * nv),
           (b_u + r * nu, b_v + r * nv, (b_u + r * eu, b_v + r * ev)),
           (b_u - r * nu, b_v - r * nv),
           (a_u - r * nu, a_v - r * nv, (a_u - r * eu, a_v - r * ev))]
    return _cut(o, model.shape, _profile_prism(o, slot, pts, arcs={1, 3}))


def slot_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    return [
        FixOption("teardrop", "Teardrop the ends",
                  "Re-cuts each rounded end that is a crown with a 45° slope up to the slot's flat top (or an apex, "
                  "for an upright slot). The flat top is a short bridge and stays; the bottom stays round.",
                  build_slot_teardrop, recommended=True),
        FixOption("oversize", "Oversize",
                  "Cuts the slot a little wider so the sag at its rounded ends still leaves the size you need.",
                  build_slot_oversize, params=[FixParam("extra", "Extra", 0.2, 0.05, 1.0, 0.05)],
                  note="The check will still mark the slot amber: it is still a horizontal slot, just one that prints "
                       "to size."),
    ]


def horizontal_hole_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    return [
        FixOption("teardrop", "Teardrop",
                  "Re-cuts the hole with a 45° apex on top. The crown becomes two self-supporting slopes and the "
                  "bottom stays round, so a pin or bolt still seats. Right for any size.",
                  build_teardrop, recommended=True),
        FixOption("oversize", "Oversize",
                  "Cuts the hole a little larger so the sag at the crown still leaves the size you need.",
                  build_oversize, params=[FixParam("extra", "Extra", 0.2, 0.05, 1.0, 0.05)],
                  note="The check will still mark the hole amber: it is still a horizontal hole, just one that prints "
                       "to size."),
        FixOption("diamond", "Diamond",
                  "An apex top and bottom. Fully self-supporting and symmetric, for a hole a bolt passes through.",
                  build_diamond),
    ]


# ---- floating holes (07) ----------------------------------------------------------------------

def _shoulder(target: Target) -> tuple[float, float, float, float, float]:
    cx, cy, z = (float(v) for v in target.data["center"])
    return cx, cy, z, float(target.data["bore_r"]), float(target.data["hole_r"])


def build_steps(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    cx, cy, z, R, r = _shoulder(target)
    lh = float(params["layer"])
    R2 = R + PROUD
    # Layer 1: a slot across the full bore, 2r wide, trimmed to the bore circle
    disc = o["BRepPrimAPI_MakeCylinder"](o["gp_Ax2"](_pnt(o, (cx, cy, z - PROUD)), _dir(o, (0, 0, 1))), R2, lh + PROUD).Shape()
    box = o["BRepPrimAPI_MakeBox"](_pnt(o, (cx - R2 - 1.0, cy - r, z - PROUD)), 2 * R2 + 2.0, 2 * r, lh + PROUD).Shape()
    slot = _common(o, disc, box)
    # Layer 2: a square the width of the hole, bridging the slot the other way
    square = o["BRepPrimAPI_MakeBox"](_pnt(o, (cx - r, cy - r, z + lh - PROUD)), 2 * r, 2 * r, lh + PROUD).Shape()
    shape = _cut(o, model.shape, slot)
    return _cut(o, shape, square)


def build_countersink(model: LoadedModel, target: Target, params: dict) -> object:
    o = _o()
    cx, cy, z, R, r = _shoulder(target)
    # A 45° frustum from just outside the bore up past where it meets the hole wall, so the cone leaves the
    # hole cleanly instead of ending on it
    r_top = max(r - 0.2, 0.05)
    R1 = R + PROUD
    h = R1 - r_top
    ax = o["gp_Ax2"](_pnt(o, (cx, cy, z - PROUD)), _dir(o, (0, 0, 1)))
    cone = o["BRepPrimAPI_MakeCone"](ax, R1, r_top, h + PROUD).Shape()
    return _cut(o, model.shape, cone)


def floating_hole_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    if target.data.get("bore_r") is None:
        return []
    return [
        FixOption("steps", "Bridging steps",
                  "Two one-layer steps at the shoulder: a slot across the bore, then a square across the slot, so the "
                  "round hole lands on bridged layers. Nothing to support, nothing to break out.",
                  build_steps, params=[FixParam("layer", "Layer", profile.layer_height_mm, 0.1, 0.6, 0.05)],
                  recommended=True),
        FixOption("countersink", "Countersink",
                  "Replaces the flat shoulder with a 45° cone from the bore up to the hole. Self-supporting.",
                  build_countersink,
                  note="Changes the seat: a bolt head or nut that sat on the flat shoulder now sits on a cone."),
    ]
