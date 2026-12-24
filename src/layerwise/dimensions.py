"""What the schematics sheet should dimension (phases 2 and 5 of the schematics plan, 18/12/2026).

From a STEP model the features a person would need to rebuild it are read off the solid's own faces: the flat
levels along X, Y and Z, the holes and bosses (grouped where they share an axis, so a counterbore belongs to its
hole), the slots, the fillets and the sloped faces. Each becomes sizes (a diameter, a slot's width and length, a
radius, an angle) and positions (a centre or a face, measured from one datum corner).

Positions are all measured from the datum, so every level and centre is pinned exactly once: a complete set with
no repeats by construction. Each one is given to a single view, the one that shows its edge as a visible line for
longest, and a round feature is sized and placed where it is seen as a circle. The three tiers cut one ranked
list at three depths (Paul's names, 19/12/2026, chosen with a tiered product in mind):

    basic      the overall sizes, and the size of every hole, boss and slot facing the view
    standard   + where each of those sits, and the main levels that are visible in the view
    complete   + every level, the radii and the angles; the sheet draws hidden edges for this one

Under them is PLAIN ("outline"): the overall sizes alone. Nobody is offered it; it is the sheet a part gets
when its dimensions cannot be worked out.

The score counts the solid's faces whose size and place the sheet pins down. Faces nothing here can pin yet
(cones, spheres, freeform skins, faces at a compound angle) are counted against it, so it never flatters.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from layerwise.drawing import FACE_ON, ROUND_DEG, Drawing, View, exact_bounds
from layerwise.model import LoadedModel

LEVELS = ("basic", "standard", "complete")
NAMES = {"basic": "Basic", "standard": "Standard", "complete": "Complete"}
PLAIN = "outline"                                 # the overall sizes alone: a fallback, never a card
OLD_NAMES = {"outline": "basic", "simple": "basic", "complex": "complete"}      # what 0.7.0 saved a choice as
VIEW_KEYS = ("top", "front", "right")
STANDARDS = {"iso": "ISO / BS 8888", "asme": "ASME Y14.5"}        # how the callouts are written and the views laid out
CBORE, DEPTH = "\u2334", "\u21a7"                 # the counterbore and depth symbols
_QUANTITY = re.compile(r"^((?:[A-Z]: )?)(\d+) x (.*)$")
_CBORE_TEXT = re.compile(r",? ?C'BORE (Ø\S+) x (\S+)")
_DEEP_TEXT = re.compile(r" x (\S+) DEEP")
DATUMS = {"bl": "Bottom left", "br": "Bottom right", "tl": "Top left", "tr": "Top right"}
ALIGNED = 0.9999                                  # |n| component above this: the face or axis runs along a model axis
MAIN_SHARE = 0.25                                 # standard keeps the levels with this share of the biggest one's area
MAIN_MOST = 4                                     # and no more than this many per axis
DRAFT_DEG = 15.0                                  # a sloped face within this of upright is called a draft
TABLE_MOST = 10                                   # more hole positions than this along a view: they go in a table
SIDE_MOST = 14                                    # the most positions measured along one side of a view
NOTES_MOST = 7                                    # and the most notes above it: beyond these a sheet cannot be read


def num(x: float) -> str:
    """12, 5.5, 0.75: a dimension figure with no trailing noughts."""
    s = f"{abs(float(x)):.2f}".rstrip("0").rstrip(".")
    return s or "0"


def size(x: float) -> str:
    """A feature's size as a figure. A size within 0.045 of a tenth is written as that tenth: Scan and Fix cuts a
    teardrop with a tool 0.02 mm proud of the hole, and a Ø10 hole must not come out of it as Ø10.04. Anything
    further off (6.35, 12.25) is the designer's and is left alone."""
    tenth = round(float(x), 1)
    return num(tenth if abs(float(x) - tenth) <= 0.045 else x)


def tok(axis: int, at: float) -> str:
    """The name of one coordinate along one model axis: what a position dimension pins."""
    return f"L{axis}:{round(float(at), 2) + 0.0:.2f}"


@dataclass
class Round:
    """The holes and bosses on one axis: a hole with its counterbore, a boss with its bore."""
    axis: int                                     # the model axis it runs along
    centre: np.ndarray
    radius: float                                 # of the widest member: where the leader touches
    bore: float                                   # of the widest hole in it (0 for a plain boss): what lies inside
                                                  # that is the hole's own step or bottom
    text: str                                     # "Ø6 THRU, C'BORE Ø10 x 3"
    faces: set[int]                               # its cylinder faces, and the steps and bottoms inside it
    key: str


@dataclass
class SlotF:
    axis: int                                     # the model axis it is cut along
    across: int                                   # the model axis its length runs along
    centre: np.ndarray
    radius: float
    long: float
    text: str
    faces: set[int]
    key: str


@dataclass
class Level:
    axis: int
    at: float
    area: float
    faces: set[int]


@dataclass
class Radius:
    """A fillet or a rounded edge: a partial cylinder, or a ring (torus)."""
    axis: int
    point: np.ndarray                             # a point on the arc
    radius: float
    faces: set[int]


@dataclass
class Slope:
    """A flat face that leans: a drafted wall, a chamfer, a wedge. Its angle alone does not place it, so its
    lowest edge is measured like a level: `foot` along the model axis it leans along, and `base` in Z."""
    fid: int
    normal: np.ndarray
    point: np.ndarray
    text: str                                     # "2° DRAFT", "45°"
    lean: int                                     # the model axis (0 or 1) its normal leans along
    foot: float                                   # where its lowest edge is along that axis
    base: float                                   # the height of its lowest edge
    area: float


@dataclass
class Features:
    lo: np.ndarray
    hi: np.ndarray
    rounds: list[Round] = field(default_factory=list)
    slots: list[SlotF] = field(default_factory=list)
    levels: list[Level] = field(default_factory=list)
    radii: list[Radius] = field(default_factory=list)
    slopes: list[Slope] = field(default_factory=list)
    needs: dict[int, list[str]] = field(default_factory=dict)      # face id -> the tokens that pin it
    beyond: int = 0                               # faces nothing here can pin yet
    decimals: int = 2                             # how fine a figure is written: 1 for a mesh, whose sizes are fitted


@dataclass
class Linear:
    """A position measured from the datum along one paper axis."""
    horizontal: bool                              # True: along paper X, drawn under the view; False: up the side
    at: float                                     # the paper coordinate, model mm
    value: float
    token: str
    start: float | None = None                    # a centre: the feature's near edge on the other paper axis
    rank: float = 0.0                             # 0 the overall size, 1 a feature's place, 2+ a level (bigger = lesser)


@dataclass
class Note:
    """A size written beside a leader."""
    at: tuple[float, float]                       # where the arrow touches, paper coordinates in model mm
    text: str
    tokens: list[str]


@dataclass
class ViewDims:
    level: str
    linear: list[Linear] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    hidden: bool = False                          # draw the hidden edges with this level
    tokens: set[str] = field(default_factory=set)
    zero: tuple[float, float] = (0.0, 0.0)        # the datum on paper (model mm): what every position is measured from
    left_out: int = 0                             # dimensions there was no room for (they are not counted as pinned)
    decimals: int = 2                             # how fine the figures are written
    tags: list[tuple[float, float, float, str]] = field(default_factory=list)    # hole table: u, v, radius, "A1"
    table: list[tuple[str, float, float, str]] = field(default_factory=list)     # hole table: tag, X, Y, what it is

    @property
    def count(self) -> int:
        return len(self.linear) + len(self.notes)


def _axis_of(v: np.ndarray) -> int | None:
    v = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(v))
    if n < 1e-9:
        return None
    a = int(np.argmax(np.abs(v)))
    return a if abs(v[a]) / n > ALIGNED else None


def features(model: LoadedModel) -> Features:
    """The model's features, read once and kept with the model."""
    if "dimension_features" not in model.cache:
        solid = model.kind == "brep" and model.face_ids is not None and bool(model.faces)
        model.cache["dimension_features"] = _features(model) if solid else _features_mesh(model)
    return model.cache["dimension_features"]


def _owner(f: Features, ax: int, at: float, v: np.ndarray, slack: float = 0.02):
    """The hole or slot a flat patch belongs to (its vertices `v`, flat at `at` along `ax`), or None: such a
    patch is pinned by that feature's callout, not by a level of its own."""
    for r in f.rounds:
        if r.axis != ax:
            continue
        o = [a for a in range(3) if a != ax]
        if float(np.hypot(v[:, o[0]] - r.centre[o[0]], v[:, o[1]] - r.centre[o[1]]).max()) <= r.bore + slack:
            return r                                              # a counterbore's step, a blind hole's bottom
                                                                  # (a boss's end face is wider: it stays a level)
    for s in f.slots:
        width_axis = next(a for a in range(3) if a not in (s.axis, s.across))
        if (ax == width_axis and abs(abs(at - s.centre[ax]) - s.radius) < slack + 0.01
                and float(np.abs(v[:, s.across] - s.centre[s.across]).max()) <= s.long / 2 + slack + 0.03):
            return s                                              # one of the slot's two flat sides
        if ax == s.axis and float(np.abs(v[:, s.across] - s.centre[s.across]).max()) <= s.long / 2 + slack \
                and float(np.abs(v[:, width_axis] - s.centre[width_axis]).max()) <= s.radius + slack:
            return s                                              # a blind slot's floor
    return None


def _features_mesh(model: LoadedModel) -> Features:
    """What can be read off a mesh (phase 5): the holes, bosses and slots fitted to its facets, to a tenth of a
    millimetre, and its flat levels. There are no faces to count, so `needs` stays empty and the sheet shows no
    score; fillets and leaning faces are not attempted."""
    from layerwise.rules import geometry
    mesh = model.mesh
    lo, hi = exact_bounds(model)
    f = Features(lo, hi, decimals=1)
    sure = bool(mesh.is_watertight)                               # only then can a hole be told through from blind
    cyls = geometry.cylinders(model)
    r1 = lambda x: round(float(x), 1)                             # noqa: E731

    def depth(c) -> str:
        if not sure:
            return ""
        ends = [c.center + c.axis * (c.length / 2 + 0.3), c.center - c.axis * (c.length / 2 + 0.3)]
        return " THRU" if not bool(mesh.contains(ends).any()) else f" x {num(r1(c.length))} DEEP"

    in_slot: set[int] = set()
    for j, s in enumerate(geometry.slots(model)):
        ax, across = _axis_of(np.round(s.axis, 3)), _axis_of(np.round(s.across, 3))
        if ax is None or across is None:
            continue
        in_slot.update(i for i, c in enumerate(cyls) if abs(c.radius - s.radius) < 0.05 and len(np.intersect1d(c.tris, s.tris)))
        ends = [s.center + s.axis * (s.length / 2 + 0.3), s.center - s.axis * (s.length / 2 + 0.3)]
        tail = "" if not sure else " THRU" if not bool(mesh.contains(ends).any()) else f" x {num(r1(s.length))} DEEP"
        centre = np.array([r1(v) for v in s.center])
        f.slots.append(SlotF(ax, across, centre, r1(s.radius * 2) / 2, r1(s.long), f"SLOT {num(r1(s.width))} x {num(r1(s.long))}{tail}",
                             set(), f"S:slot{j}"))
    groups: dict[tuple, list] = {}
    for i, c in enumerate(cyls):
        ax = _axis_of(np.round(c.axis, 3))
        if i in in_slot or c.coverage_deg < ROUND_DEG or ax is None:
            continue
        o = [a for a in range(3) if a != ax]
        groups.setdefault((ax, r1(c.center[o[0]]), r1(c.center[o[1]])), []).append(c)
    for (ax, p, q), cs in groups.items():
        bosses = sorted((c for c in cs if not c.concave), key=lambda c: -c.radius)
        holes = sorted((c for c in cs if c.concave), key=lambda c: c.radius)
        parts = [f"Ø{num(r1(c.diameter))}" for c in bosses]
        for n, c in enumerate(holes):
            parts.append(f"Ø{num(r1(c.diameter))}{depth(c)}" if n == 0 else f"C'BORE Ø{num(r1(c.diameter))} x {num(r1(c.length))}")
        widest = max(cs, key=lambda c: c.radius)
        centre = widest.center.copy()
        o = [a for a in range(3) if a != ax]
        centre[o[0]], centre[o[1]] = p, q
        f.rounds.append(Round(ax, centre, r1(widest.diameter) / 2, r1(holes[-1].diameter) / 2 if holes else 0.0, ", ".join(parts),
                              set(), f"S:round{len(f.rounds)}"))
    least = max(2.0, 0.0005 * float(mesh.area))                   # a flat patch smaller than this is a facet, not a level
    round_tris = np.zeros(len(mesh.faces), dtype=bool)            # the strips of a hole's wall are flat and square to an
    for c in cyls:                                                # axis where they cross it: they are not levels
        round_tris[c.tris] = True
    areas: dict[tuple[int, float], float] = {}
    for tris, normal, area in zip(mesh.facets, mesh.facets_normal, mesh.facets_area):
        ax = _axis_of(normal)
        if ax is None or area < least or round_tris[tris].mean() > 0.5:
            continue
        v = mesh.vertices[np.unique(mesh.faces[tris])]
        at = round(float(v[:, ax].mean()), 2)
        if _owner(f, ax, at, v, slack=0.15) is None:
            areas[(ax, at)] = areas.get((ax, at), 0.0) + float(area)
    f.levels = [Level(ax, at, area, set()) for (ax, at), area in sorted(areas.items())]
    return f


def _features(model: LoadedModel) -> Features:
    from layerwise.rules import geometry
    mesh = model.mesh
    lo, hi = exact_bounds(model)
    f = Features(lo, hi)
    tri_face = model.face_ids
    verts_of: dict[int, np.ndarray] = {}

    def verts(fid: int) -> np.ndarray:
        if fid not in verts_of:
            verts_of[fid] = mesh.vertices[np.unique(mesh.faces[np.flatnonzero(tri_face == fid)])]
        return verts_of[fid]

    # ---- round features and fillets: the cylinders
    cyl_faces: dict[int, int] = {}                                    # face id -> index into cyls
    cyls = geometry.cylinders(model)
    for i, c in enumerate(cyls):
        for fid in np.unique(tri_face[c.tris]):
            if model.faces[int(fid)].surface == "cylinder":
                cyl_faces[int(fid)] = i
    slot_arc: dict[int, int] = {}                                     # cylinder index -> slot index
    for j, s in enumerate(geometry.slots(model)):
        ax, across = _axis_of(s.axis), _axis_of(s.across)
        arcs = [i for i, c in enumerate(cyls) if abs(c.radius - s.radius) < 0.01 and len(np.intersect1d(c.tris, s.tris))]
        if ax is None or across is None:
            continue                                                  # a slot at an angle: its faces stay unpinned
        for i in arcs:
            slot_arc[i] = len(f.slots)
        thru = not bool(mesh.contains([s.center + s.axis * (s.length / 2 + 0.2), s.center - s.axis * (s.length / 2 + 0.2)]).any())
        text = f"SLOT {size(s.width)} x {size(s.long)}" + (" THRU" if thru else f" x {size(s.length)} DEEP")
        f.slots.append(SlotF(ax, across, s.center.copy(), float(s.radius), float(s.long), text, set(), f"S:slot{j}"))
    groups: dict[tuple, list[int]] = {}
    for i, c in enumerate(cyls):
        ax = _axis_of(c.axis)
        if i in slot_arc or c.coverage_deg < ROUND_DEG or ax is None:
            continue
        others = [a for a in range(3) if a != ax]
        groups.setdefault((ax, round(float(c.center[others[0]]), 2), round(float(c.center[others[1]]), 2)), []).append(i)
    in_round: dict[int, int] = {}
    for (ax, _p, _q), members in groups.items():
        cs = [cyls[i] for i in members]
        bosses = sorted((c for c in cs if not c.concave), key=lambda c: -c.radius)
        holes = sorted((c for c in cs if c.concave), key=lambda c: c.radius)
        parts = [f"Ø{size(c.diameter)}" for c in bosses]
        for n, c in enumerate(holes):
            ends = [c.center + c.axis * (c.length / 2 + 0.2), c.center - c.axis * (c.length / 2 + 0.2)]
            thru = not bool(mesh.contains(ends).any())
            if n == 0:
                parts.append(f"Ø{size(c.diameter)} THRU" if thru else f"Ø{size(c.diameter)} x {size(c.length)} DEEP")
            else:
                parts.append(f"C'BORE Ø{size(c.diameter)} x {size(c.length)}")
        widest = max(cs, key=lambda c: c.radius)
        for i in members:
            in_round[i] = len(f.rounds)
        f.rounds.append(Round(ax, widest.center.copy(), float(widest.radius), float(holes[-1].radius) if holes else 0.0,
                              ", ".join(parts), set(), f"S:round{len(f.rounds)}"))

    # ---- every face: what pins it
    level_faces: dict[tuple[int, float], list[int]] = {}
    for fid, info in model.faces.items():
        if not len(verts(fid)):
            f.needs[fid] = [f"X:{fid}"]                              # a face the mesher gave no triangles
            f.beyond += 1
        elif info.surface == "cylinder" and fid in cyl_faces:
            i = cyl_faces[fid]
            c = cyls[i]
            if i in slot_arc:
                s = f.slots[slot_arc[i]]
                s.faces.add(fid)
                f.needs[fid] = [s.key] + [tok(a, s.centre[a]) for a in range(3) if a != s.axis]
            elif i in in_round:
                r = f.rounds[in_round[i]]
                r.faces.add(fid)
                f.needs[fid] = [r.key] + [tok(a, r.centre[a]) for a in range(3) if a != r.axis]
            else:
                ax = _axis_of(c.axis)
                if ax is None or c.coverage_deg >= ROUND_DEG:
                    f.needs[fid] = [f"X:{fid}"]                      # a round feature at an angle
                    f.beyond += 1
                else:
                    f.radii.append(Radius(ax, mesh.triangles_center[np.flatnonzero(tri_face == fid)].mean(axis=0),
                                          float(c.radius), {fid}))
                    f.needs[fid] = [f"R:{fid}"]
        elif info.surface == "torus" and info.axis is not None and _axis_of(info.axis) is not None and info.radius:
            tris = np.flatnonzero(tri_face == fid)
            f.radii.append(Radius(_axis_of(info.axis), mesh.triangles_center[tris[len(tris) // 2]], float(info.radius), {fid}))
            f.needs[fid] = [f"R:{fid}"]
        elif info.surface == "plane" and info.normal is not None:
            n = np.asarray(info.normal, dtype=float)
            ax = _axis_of(n)
            if ax is not None:
                level_faces.setdefault((ax, round(float(verts(fid)[:, ax].mean()), 2)), []).append(fid)
                continue
            n = n / np.linalg.norm(n)
            lean = 0 if abs(n[0]) >= abs(n[1]) else 1
            if abs(n[1 - lean]) > 0.02:
                f.needs[fid] = [f"X:{fid}"]                          # a compound angle: no view shows it true
                f.beyond += 1
                continue
            tilt = float(np.degrees(np.arcsin(min(1.0, abs(n[2])))))                         # off upright
            text = f"{num(round(tilt, 1))}° DRAFT" if tilt <= DRAFT_DEG else f"{num(round(90.0 - tilt, 1))}°"
            v = verts(fid)
            low = v[v[:, 2] < v[:, 2].min() + 0.02]
            sl = Slope(fid, n, v.mean(axis=0), text, lean, round(float(low[:, lean].mean()), 2), round(float(v[:, 2].min()), 2),
                       float(info.area))
            f.slopes.append(sl)
            f.needs[fid] = [f"A:{fid}", tok(lean, sl.foot), tok(2, sl.base)]
        else:
            f.needs[fid] = [f"X:{fid}"]                              # a cone, a sphere, a freeform skin
            f.beyond += 1

    # ---- flat faces that belong to a hole or a slot are pinned by its callout, not by a level of their own
    for (ax, at), fids in sorted(level_faces.items()):
        free: list[int] = []
        for fid in fids:
            owner = _owner(f, ax, at, verts(fid))
            if owner is not None:
                owner.faces.add(fid)
                f.needs[fid] = [owner.key]
            else:
                free.append(fid)
        if free:
            f.levels.append(Level(ax, at, float(sum(model.faces[i].area for i in free)), set(free)))
            for fid in free:
                f.needs[fid] = [tok(ax, at)]
    # ---- a leaning face that stands on a fillet is measured to the corner it would make with the floor under the
    # fillet, as a drawing does (the theoretical sharp corner), not to the line where the fillet happens to start
    rounded = {fid for r in f.radii for fid in r.faces}
    if f.slopes and rounded:
        pairs, edges = mesh.face_adjacency, mesh.face_adjacency_edges
        zs = mesh.vertices[:, 2]
        for sl in f.slopes:
            mine = tri_face[pairs] == sl.fid
            for row in np.flatnonzero(mine[:, 0] != mine[:, 1]):
                if zs[edges[row]].max() > sl.base + 0.02:
                    continue                                          # not along its lowest edge
                other = int(tri_face[pairs[row][0 if mine[row, 1] else 1]])
                if other in rounded:
                    floor = round(float(verts(other)[:, 2].min()), 2)
                    if floor < sl.base - 0.05 and abs(sl.normal[sl.lean]) > 1e-6:
                        sl.foot = round(float(sl.foot - sl.normal[2] * (floor - sl.base) / sl.normal[sl.lean]), 2)
                        sl.base = floor
                        f.needs[sl.fid] = [f"A:{sl.fid}", tok(sl.lean, sl.foot), tok(2, sl.base)]
                    break
    # ---- the lowest edge of every leaning face is a place to measure too, where no flat face is there already
    for sl in f.slopes:
        for ax, at in ((sl.lean, sl.foot), (2, sl.base)):
            lv = next((x for x in f.levels if x.axis == ax and abs(x.at - at) < 0.011), None)
            if lv is None:
                f.levels.append(Level(ax, at, sl.area, set()))
            elif not lv.faces:
                lv.area += sl.area                                    # several leaning faces standing on one line
    return f


def _paper_axis(view: View, axis: int) -> tuple[str, float] | None:
    """Which paper axis a model axis lies along in this view ("u" or "v") and its sign, or None when it points
    at the eye."""
    if abs(view.xdir[axis]) > ALIGNED:
        return "u", float(np.sign(view.xdir[axis]))
    if abs(view.ydir[axis]) > ALIGNED:
        return "v", float(np.sign(view.ydir[axis]))
    return None


def _seen(view: View, which: str, at: float) -> float:
    """How much visible straight line the view has on the paper line u = at (which "u") or v = at."""
    k = 0 if which == "u" else 1
    total = 0.0
    for p in view.visible:
        if len(p) == 2 and abs(p[0][k] - at) < 0.03 and abs(p[1][k] - at) < 0.03:
            total += float(abs(p[1][1 - k] - p[0][1 - k]))
    return total


def assign(feats: Features, drawing: Drawing) -> dict[tuple[int, float], tuple[str, float]]:
    """Which view dimensions each level: (axis, at) -> (view key, visible length there). The view that shows the
    level's edge as a visible line for longest; front, then top, then right when they tie."""
    out: dict[tuple[int, float], tuple[str, float]] = {}
    for lv in feats.levels:
        best = None
        for key in ("front", "top", "right"):
            view = drawing.views[key]
            pa = _paper_axis(view, lv.axis)
            if pa is None:
                continue
            seen = _seen(view, pa[0], lv.at * pa[1])
            if best is None or seen > best[1] + 1e-6:
                best = (key, seen)
        if best is not None:
            out[(lv.axis, lv.at)] = best
    return out


def plan_view(feats: Features, drawing: Drawing, key: str, level: str, datum: str = "bl",
              assigned: dict | None = None) -> ViewDims:
    """The dimensions of one view at one level, not yet placed. A view can only hold so many: the least important
    beyond SIDE_MOST a side and NOTES_MOST notes are left out, and what they would have pinned is not counted."""
    d = _plan_view(feats, drawing, key, level, datum, assigned)
    for horizontal in (True, False):
        side = sorted((x for x in d.linear if x.horizontal == horizontal), key=lambda x: x.rank)
        for x in side[SIDE_MOST:]:
            d.linear.remove(x)
            d.left_out += 1
            if not any(y.token == x.token for y in d.linear):
                d.tokens.discard(x.token)
    for note in d.notes[NOTES_MOST:]:                 # sizes come first in the list, then radii, then angles
        d.left_out += 1
        d.tokens.difference_update(note.tokens)
    del d.notes[NOTES_MOST:]
    return d


def _plan_view(feats: Features, drawing: Drawing, key: str, level: str, datum: str, assigned: dict | None) -> ViewDims:
    view = drawing.views[key]
    assigned = assign(feats, drawing) if assigned is None else assigned
    u0, u1, v0, v1 = view.box
    left, bottom = datum[1] == "l", datum[0] == "b"
    du = (u0 if left else u1) if key != "right" else u0              # the right view is measured from the part's front
    dv = (v0 if bottom else v1) if key != "top" else v0              # and so is the top view
    d = ViewDims(level, hidden=level == "complete", zero=(du, dv), decimals=feats.decimals)
    ua, va = int(np.argmax(np.abs(view.xdir))), int(np.argmax(np.abs(view.ydir)))
    su, sv = float(np.sign(view.xdir[ua])), float(np.sign(view.ydir[va]))

    def add(horizontal: bool, at: float, token: str, start: float | None, rank: float) -> None:
        zero = du if horizontal else dv
        if abs(at - zero) < 1e-6 or any(x.horizontal == horizontal and abs(x.at - at) < 1e-6 for x in d.linear):
            d.tokens.add(token)                                       # the datum itself, or a place already measured
            return
        d.linear.append(Linear(horizontal, at, abs(at - zero), token, start, rank))
        d.tokens.add(token)

    add(True, u1 if abs(du - u0) < 1e-9 else u0, tok(ua, (u1 if abs(du - u0) < 1e-9 else u0) * su), None, 0.0)
    add(False, v1 if abs(dv - v0) < 1e-9 else v0, tok(va, (v1 if abs(dv - v0) < 1e-9 else v0) * sv), None, 0.0)
    if level == PLAIN:
        return d

    # ---- holes, bosses and slots seen face on: their size as a note, one note for all that read the same
    facing: list[tuple[float, float, float, float, str, str]] = []   # u, v, half w, half h, text, key
    for r in feats.rounds:
        if abs(view.eye[r.axis]) > FACE_ON:
            u, v = view.on_paper(r.centre)[0]
            facing.append((float(u), float(v), r.radius, r.radius, r.text, r.key))
    for s in feats.slots:
        if abs(view.eye[s.axis]) > FACE_ON:
            u, v = view.on_paper(s.centre)[0]
            hw, hh = (s.long / 2, s.radius) if s.across == ua else (s.radius, s.long / 2)
            facing.append((float(u), float(v), hw, hh, s.text, s.key))
    by_text: dict[str, list] = {}
    for item in facing:
        by_text.setdefault(item[4], []).append(item)
    # with more places than can be labelled along a view, each feature is tagged instead and its place goes in a
    # table on a second page: A1, A2 ... for the first kind, B1 ... for the next
    tabled = level in ("standard", "complete") and max(len({round(it[0], 2) for it in facing}),
                                                       len({round(it[1], 2) for it in facing}), 0) > TABLE_MOST
    for kind, (text, items) in enumerate(sorted(by_text.items())):
        u, v, hw, hh, _t, _k = max(items, key=lambda it: (it[1], -it[0]))          # the one nearest the top
        a = np.radians(58.0)
        touch = (u + hw * np.cos(a), v + hh * np.sin(a)) if abs(hw - hh) < 1e-9 else (u, v + hh)
        label = (f"{len(items)} x " if len(items) > 1 else "") + text
        if tabled:
            letter = chr(ord("A") + kind % 26)
            label = f"{letter}: {label}"
            for n, it in enumerate(sorted(items, key=lambda it: (-it[1], it[0])), 1):
                d.tags.append((it[0], it[1], max(it[2], it[3]), f"{letter}{n}"))
                d.table.append((f"{letter}{n}", abs(it[0] - du), abs(it[1] - dv), text))
                d.tokens.update((tok(ua, it[0] * su), tok(va, it[1] * sv)))
        d.notes.append(Note((float(touch[0]), float(touch[1])), label, [it[5] for it in items]))
        d.tokens.update(it[5] for it in items)
    if level == "basic":
        return d

    # ---- where each of them sits (unless the table says), and the levels this view was given
    for u, v, hw, hh, _text, _key in facing if not tabled else []:
        add(True, u, tok(ua, u * su), v - hh, 1.0)
        add(False, v, tok(va, v * sv), u + hw, 1.0)
    mine: dict[int, list[Level]] = {}
    for lv in feats.levels:
        got = assigned.get((lv.axis, lv.at))
        if got is not None and got[0] == key and feats.lo[lv.axis] + 0.01 < lv.at < feats.hi[lv.axis] - 0.01:
            mine.setdefault(lv.axis, []).append(lv)
    for axis, lvs in mine.items():
        pa = _paper_axis(view, axis)
        lvs.sort(key=lambda lv: -lv.area)
        if level == "standard":
            seen = [lv for lv in lvs if assigned[(lv.axis, lv.at)][1] > 0.0]       # hidden edges are not drawn here
            lvs = [lv for lv in seen if lv.area >= MAIN_SHARE * seen[0].area][:MAIN_MOST] if seen else []
        for n, lv in enumerate(lvs):
            add(pa[0] == "u", lv.at * pa[1], tok(axis, lv.at), None, 2.0 + n)
    if level == "standard":
        return d

    # ---- complete: the radii and the angles, where the view shows them true
    by_r: dict[str, list[Radius]] = {}
    for r in feats.radii:
        if abs(view.eye[r.axis]) > FACE_ON:
            by_r.setdefault(f"R{num(r.radius)}", []).append(r)
    for text, items in sorted(by_r.items()):
        p = max((view.on_paper(r.point)[0] for r in items), key=lambda q: (q[1], -q[0]))
        d.notes.append(Note((float(p[0]), float(p[1])), (f"{len(items)} x " if len(items) > 1 else "") + text,
                            [f"R:{fid}" for r in items for fid in r.faces]))
        d.tokens.update(f"R:{fid}" for r in items for fid in r.faces)
    by_a: dict[str, list[Slope]] = {}
    for s in feats.slopes:
        if abs(float(s.normal @ view.eye)) < 0.02:                    # seen edge on: its angle shows true
            by_a.setdefault(s.text, []).append(s)
    for text, items in sorted(by_a.items()):
        p = max((view.on_paper(s.point)[0] for s in items), key=lambda q: (q[1], -q[0]))
        d.notes.append(Note((float(p[0]), float(p[1])), (f"{len(items)} x " if len(items) > 1 else "") + text,
                            [f"A:{s.fid}" for s in items]))
        d.tokens.update(f"A:{s.fid}" for s in items)
    return d


def styled(text: str, standard: str | None) -> str:
    """A callout as a drawing standard writes it (Paul, 23/12/2026: "lets do the drawing standard setting, default
    to ISO / BS 8888"). The features are read into one plain form ("4 x Ø5.5 THRU, C'BORE Ø10 x 2.5", "Ø6 x 12
    DEEP") and turned here, so nothing else has to know:

        asme    4X Ø5.5 THRU ⌴ Ø10 ↧ 2.5     the counterbore and depth symbols, THRU kept
        iso     4x Ø5.5 ⌴ Ø10 ↧ 2.5          the same symbols; a hole with no depth given goes through

    The ISO form is written from memory of ISO 129-1:2018, not from the standard's text (it is paywalled): check
    it against a copy before the sheet is ever sold as compliant. With no standard the plain form is returned."""
    if standard not in STANDARDS:
        return text
    head = ""
    m = _QUANTITY.match(text)
    if m:
        head = f"{m.group(1)}{m.group(2)}{'x' if standard == 'iso' else 'X'} "
        text = m.group(3)
    text = _CBORE_TEXT.sub(rf" {CBORE} \1 {DEPTH} \2", text)
    text = _DEEP_TEXT.sub(rf" {DEPTH} \1", text)
    if standard == "iso":
        text = text.replace(" THRU", "")
    return head + text


def restyle(d: ViewDims, standard: str | None) -> ViewDims:
    """One view's notes and hole table rewritten for a drawing standard, in place."""
    if standard in STANDARDS:
        for note in d.notes:
            note.text = styled(note.text, standard)
        d.table = [(tag, x, y, styled(what, standard)) for tag, x, y, what in d.table]
    return d


def plan(model: LoadedModel, drawing: Drawing, levels: dict[str, str], datum: str = "bl",
         standard: str | None = None) -> dict[str, ViewDims]:
    """The whole sheet: view key -> its dimensions at the level asked for, its callouts written as `standard`
    writes them (the plain form when none is named)."""
    feats = features(model)
    assigned = assign(feats, drawing)
    return {key: restyle(plan_view(feats, drawing, key, levels.get(key, PLAIN), datum, assigned), standard) for key in VIEW_KEYS}


def defined(model: LoadedModel, sheet: dict[str, ViewDims]) -> tuple[int, int]:
    """(faces whose size and place the sheet pins down, faces in all)."""
    feats = features(model)
    have = {tok(a, feats.lo[a]) for a in range(3)} | {tok(a, feats.hi[a]) for a in range(3)}
    for d in sheet.values():
        have |= d.tokens
        have |= {t for n in d.notes for t in n.tokens}
    return sum(all(t in have for t in need) for need in feats.needs.values()), len(feats.needs)


def suggest(model: LoadedModel, drawing: Drawing, datum: str = "bl", most: int = 14) -> dict[str, str]:
    """The fullest level of each view that stays readable: no more than `most` dimensions in it."""
    feats = features(model)
    assigned = assign(feats, drawing)
    out = {}
    for key in VIEW_KEYS:
        pick = LEVELS[0]
        for level in LEVELS:
            if plan_view(feats, drawing, key, level, datum, assigned).count <= most:
                pick = level
        out[key] = pick
    return out
