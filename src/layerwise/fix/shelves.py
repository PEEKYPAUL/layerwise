"""Shelf fixes: the option for a flat face hanging out from a wall on one edge (check 02, kind "cantilever").

The first training part (11/12/2026): a moulded trim printed on its long edge, with clip frames, locating tabs and boss
flats standing 2 to 6 mm out of the inside of its skin. Each has a flat underside held along one edge and nothing
under the rest: seventeen cantilevers, the part's real trouble, and the wizard had nothing to offer for any of
them. A lip (lips.py) is the same thing drawn long and narrow off a plane wall; these are short, any outline
(a trapezoid, rounded corners, a window through the middle), and the wall they hang from is the trim's freeform
skin, leaning 20 to 55 degrees away under them.

Data from the rule (r02 shelf_geometry): origin, axis, out (the frame of the edge the face hangs from), width (how
far the face reaches out from that edge), t_lo / t_hi (the ends of the edge), f_lo / f_hi (the face's own extent
along it), z (the underside), face (its B-rep index), and `alts`: the same for the face's other straight anchored
edges, longest first. The flat under a round boss is held along the boss for 5 mm and along the wall for 3; a
wedge cannot stand on the boss (it curves away underneath), so the fix tries each edge in turn and takes the
first whose wall will carry it.

  wedge   a wedge fused under the face: a flat slope from the face's outer edge down and back to the wall at the
          chosen angle from horizontal (45° by default, the rule's own limit), so the overhang prints as a chamfer
          with no support. Its sides follow the face's own outline (a trapezoid, cut or rounded corners), carried
          straight down by the kernel.

  support a block of its own stood between the face and what stands under it, a layer of air above and below
          (0.6.14, Paul, 14/12/2026): supports.py. The part is not edited.

  join    the face carried straight down onto what stands under it, and fused to both (0.6.13). Paul, 11/12/2026,
          looking at the first wedges on the trim: "the part has a lot of symmetry ... you added a chamfer but it
          could have been joined together instead", with the flat under one boss drawn down onto the top of its
          twin 14 mm below. The trim is mirrored top to bottom, so nearly every tab hanging from its skin has its
          twin standing under it. The rule measures that (`below`); the option is only there when the whole
          face has a top under it. The column keeps the face's own outline, window and all, so a clip frame, which
          a wedge is refused under, can be joined to the frame below it with the window left open down the middle.
          It is buried in the feature below as the wedge is in the wall, never deeper than that feature is thick,
          and where the wall behind leans away the gap is filled back to the wall's measured line, so no slot is
          left between the column and the wall.

A face with an opening through it (the trim's clip frames: a window for the mating clip) is refused. The kernel
will carry the window down through the wedge, and the first build did, but what is left under the bar in front of
the window is a wedge that ends on a knife edge in mid-air over the window's shaft, which check 10 rightly calls
thin; and the window is a feature, which a fix must not build under (Paul's rule, 08/12/2026, as a lip's chamfer
is refused over a hole). Those are left for support.

The wall is measured, not assumed. Rays from under the face's outer edge, back toward the wall, every quarter
millimetre down and at five places along the edge, give every stretch of material on the way back (a rib standing
under the shelf, then the wall). The wedge's back is put, at each level, as far forward as it can be while sitting
inside material on every one of those rays with a skin left behind it. The slope is followed down until it has
run INTO that line; a wall leaning away
makes that further down than the face is wide, and a wall leaning away faster than the slope never meets it:
that shelf is refused, as is one with an opening in the wall where the wedge would land (Paul's rule, 08/12/2026:
never cover a feature behind a fix) or a wall too thin or too curved to bury the wedge's back in. The wedge's
back follows the measured wall, buried BURY inside it, so no tool face lies on an existing one (the lessons of
the cowl's ring chamfer and the panel's lips).

The wedge's sides are another matter: they come straight down from the face's outline, and a rib standing under
the shelf flush with its edge has a face in that same plane. On the trim's clip frame the plain fuse then handed
back a shape with no solid in it. The kernel's fuzzy tolerance settles it (0.01 mm: one valid solid; 0.05 was too
much and came back invalid), so the fuse is tried plain first and then with a hundredth, then two.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.fix.base import FixOption, FixParam, Target
from layerwise.fix.bosses import _fuse
from layerwise.fix.clearance import Blocked
from layerwise.fix.holes import _common, _o, _pnt, _unit
from layerwise.model import LoadedModel
from layerwise.rules.base import PrinterProfile

PROUD = 0.3           # mm the wedge runs up into the shelf at its back
BURY = 0.4            # mm the wedge's back sits inside the wall
SKIN = 0.3            # mm of wall that must be left behind the wedge's back
STEP = 0.25           # mm between the levels the wall is measured at
ALONG = 1.5           # mm between the places along the edge the wall is measured at (clearance.py's own spacing:
                      # close enough that a hole in the wall cannot sit between two of them)
RECESS = 0.8          # mm a ray may find the wall further back than most do before that is a pocket, not the wall
SHORT = 0.05          # mm the part of the wedge behind the edge stops short of each end of the edge
JOIN_SHORT = (SHORT, -0.3, 0.4)   # the same for a join's fill, one for each way of building it (see build_join)
LEFT = "Left as it is: let the slicer support this one."


class _Shelf:
    """The frame of the edge the face hangs from: s out of the wall, t along the edge, z up."""

    def __init__(self, d: dict) -> None:
        self.origin = np.asarray(d["origin"], dtype=float)
        self.axis = _unit(d["axis"])
        self.out = _unit(d["out"])
        self.width = float(d["width"])
        self.t_lo, self.t_hi = float(d["t_lo"]), float(d["t_hi"])
        self.f_lo, self.f_hi = float(d["f_lo"]), float(d["f_hi"])
        self.z = float(d["z"])
        self.face = int(d["face"])

    def P(self, s: float, t: float, z: float) -> np.ndarray:
        return self.origin + s * self.out + t * self.axis + np.array([0.0, 0.0, z])


def wall_profile(model: LoadedModel, sh: _Shelf, depth: float, reach_back: float):
    """The wall under the shelf, level by level: (h, back, state), arrays over the levels. h is the depth below the
    underside. back is where the wedge's back can sit at that level (s, out of the wall positive): the furthest
    forward place that is inside material on every ray, BURY in from where that material starts where there is
    room, with SKIN of it left behind. state is 0 where there is such a place, 1 where some ray finds no material
    at all within reach, or finds it well behind where most of the others do (an opening in the wall: a hole
    through it, a slot, a pocket), 2 where the rays find material but no one place inside all of it (a wall too
    thin, or curving too much along the edge)."""
    mesh = model.mesh
    hs = np.arange(STEP, depth + 1e-9, STEP)
    run = sh.t_hi - sh.t_lo
    ts = (np.linspace(sh.t_lo + 0.3, sh.t_hi - 0.3, min(max(5, int(math.ceil(run / ALONG)) + 1), 60)) if run > 1.0
          else np.array([(sh.t_lo + sh.t_hi) / 2.0]))
    s0 = sh.width - 0.05
    origins = np.array([sh.P(s0, t, sh.z - h) for h in hs for t in ts])
    dirs = np.tile(-sh.out, (len(origins), 1))
    started_in = np.asarray(mesh.contains(origins), dtype=bool)
    locs, rays, _ = mesh.ray.intersects_location(origins, dirs, multiple_hits=True)
    dist = np.linalg.norm(locs - origins[rays], axis=1) if len(locs) else np.zeros(0)
    runs: list[list[tuple[float, float]]] = []            # per ray: (starts, ends) of each stretch of material
    for r in range(len(origins)):
        d = np.sort(dist[rays == r])
        d = d[np.concatenate([[True], np.diff(d) > 1e-4])] if len(d) else d      # one hit per crossing
        s = [s0 - float(x) for x in d]
        if started_in[r]:
            s = [s0] + s                                  # something already stands under the outer edge here
        if len(s) % 2:
            s.append(-1e9)                                # no way out found: solid as far as it matters
        runs.append([(a, b) for a, b in zip(s[0::2], s[1::2]) if a > -reach_back])
    back = np.full(len(hs), -np.inf)
    state = np.zeros(len(hs), dtype=int)
    n = len(ts)
    for i in range(len(hs)):
        level = runs[i * n:(i + 1) * n]
        if any(not ray for ray in level):
            state[i] = 1
            continue
        first = np.array([ray[0][0] for ray in level])
        if float(np.median(first) - first.min()) > RECESS:
            state[i] = 1                                  # a few rays go in deeper than the wall: a pocket in it
            continue

        def room(s: float, margin: float) -> bool:
            return all(any(a - margin >= s - 1e-9 and s - SKIN >= b - 1e-9 for a, b in ray) for ray in level)

        for margin in (BURY, 0.15):                       # buried properly where there is room, else just inside
            places = sorted({a - margin for ray in level for a, _ in ray}, reverse=True)
            found = next((s for s in places if room(s, margin)), None)
            if found is not None:
                back[i] = found
                break
        else:
            state[i] = 2
    return hs, back, state


def section(model: LoadedModel, sh: _Shelf, angle: float) -> list[tuple[float, float]]:
    """The wedge's cross-section as (s, z) points: the outer bottom edge of the shelf, down the slope to where it
    has run into the wall, up the wall's own line (buried inside it), and back. Raises Blocked when the wall
    cannot take it."""
    k = math.tan(math.radians(angle))                                # mm down per mm back
    reach_back = 3.0 * sh.width + 6.0                                # a wall further back than this is an opening
    depth = min(60.0, 8.0 * sh.width * k + 6.0)
    hs, back, state = wall_profile(model, sh, depth, reach_back)
    slope = sh.width - hs / k                                        # where the sloped face is at each level
    foot = None
    for i in range(len(hs)):
        if state[i] == 1:
            raise Blocked("A wedge under this shelf would cover an opening in the wall under it (a hole, a slot, a "
                          f"pocket or the end of the wall). {LEFT}")
        if state[i] == 2:
            raise Blocked("The wall under this shelf is too thin, or curves too much along it, for a wedge to be "
                          f"fused into. {LEFT}")
        if slope[i] <= back[i]:
            foot = i
            break
    if foot is None:
        raise Blocked(f"The wall under this shelf leans away faster than a {angle:.0f}° slope can follow, or ends "
                      f"before the slope reaches it, so a wedge would have nothing to stand on. {LEFT}")
    pts = [(sh.width, sh.z), (float(slope[foot]), sh.z - float(hs[foot]))]
    pts += [(float(min(back[i], slope[i] - 0.02)), sh.z - float(hs[i])) for i in range(foot - 1, -1, -1)]
    pts.append((float(min(back[0], -0.05)), sh.z + PROUD))
    return pts


def _prism(o, sh: _Shelf, poly, t0: float, t1: float):
    """A straight prism: the (s, z) polygon drawn at t0 and carried along the edge to t1."""
    wire = o["BRepBuilderAPI_MakeWire"]()
    pts = list(poly)
    for a, b in zip(pts, pts[1:] + pts[:1]):
        if math.hypot(a[0] - b[0], a[1] - b[1]) < 1e-6:
            continue
        wire.Add(o["BRepBuilderAPI_MakeEdge"](_pnt(o, sh.P(a[0], t0, a[1])), _pnt(o, sh.P(b[0], t0, b[1]))).Edge())
    face = o["BRepBuilderAPI_MakeFace"](wire.Wire(), True).Face()
    v = sh.axis * (t1 - t0)
    return o["BRepPrimAPI_MakePrism"](face, o["gp_Vec"](float(v[0]), float(v[1]), float(v[2]))).Shape()


def _clip(poly, lo: float, hi: float) -> list[tuple[float, float]]:
    """The part of the section between s = lo and s = hi, as one polygon (empty when there is none)."""
    from shapely.geometry import Polygon, box
    p = Polygon(poly)
    if not p.is_valid:
        p = p.buffer(0)
    zs = [q[1] for q in poly]
    part = p.intersection(box(lo, min(zs) - 1.0, hi, max(zs) + 1.0))
    if part.is_empty or part.area < 1e-4:
        return []
    if part.geom_type != "Polygon":
        part = max(getattr(part, "geoms", [part]), key=lambda g: g.area)
        if part.geom_type != "Polygon":
            return []
    return [(float(x), float(y)) for x, y in list(part.exterior.coords)[:-1]]


def _fuse_sure(shape, tool):
    """Fuse the wedge on and make sure of the result: one valid solid. Plain first, then with the kernel's fuzzy
    tolerance, which it needs where a side of the wedge lies in the plane of a face already there."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    try:
        from OCP.collections import List_TopoDS_Shape as ShapeList
    except ImportError:  # pragma: no cover (older cadquery-ocp)
        from OCP.TopTools import TopTools_ListOfShape as ShapeList
    from layerwise.model.step_loader import check_shape
    for fuzzy in (0.0, 0.01, 0.02):
        op = BRepAlgoAPI_Fuse()
        args, tools = ShapeList(), ShapeList()
        args.Append(shape)
        tools.Append(tool)
        op.SetArguments(args)
        op.SetTools(tools)
        if fuzzy:
            op.SetFuzzyValue(fuzzy)
        op.Build()
        if not op.IsDone():
            continue
        out = op.Shape()
        valid, n_solids = check_shape(out)
        if valid and n_solids == 1:
            return out
    raise ValueError("the kernel could not fuse the wedge onto the part")


def _wires(face) -> int:
    from OCP.TopAbs import TopAbs_WIRE
    from OCP.TopExp import TopExp_Explorer
    n = 0
    ex = TopExp_Explorer(face, TopAbs_WIRE)
    while ex.More():
        n += 1
        ex.Next()
    return n


def build_wedge(model: LoadedModel, target: Target, params: dict) -> object:
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf
    o = _o()
    face = model.brep_face(int(target.data["face"]))
    if face is None:
        raise ValueError("the model has changed under this finding; run the checks again")
    if _wires(face) > 1:
        raise Blocked("This shelf has an opening through it (a window or a slot), and a wedge would be built under "
                      f"it. {LEFT}")
    # the edge the rule took first, then the face's other anchored edges: the first whose wall will carry a wedge
    sh = poly = refusal = None
    for d in [target.data, *target.data.get("alts", [])]:
        if not d.get("wedge", True):
            continue                                       # an edge too short to stand a wedge on (join only)
        sh = _Shelf({**target.data, **d})
        try:
            poly = section(model, sh, float(params["angle"]))
            break
        except Blocked as exc:
            refusal = refusal or exc
    if poly is None:
        raise refusal or ValueError("this face has no edge a wedge could stand on")
    z_lo = min(q[1] for q in poly)
    # In front of the edge the wedge keeps the face's own outline: the face, lifted PROUD into the shelf, is
    # carried straight down past the section's foot, and the section cuts the slope and the top out of it.
    lift = gp_Trsf()
    lift.SetTranslation(o["gp_Vec"](0.0, 0.0, PROUD))
    raised = BRepBuilderAPI_Transform(face, lift, True).Shape()
    column = o["BRepPrimAPI_MakePrism"](raised, o["gp_Vec"](0.0, 0.0, -(PROUD + sh.z - z_lo + 1.0))).Shape()
    front = _clip(poly, -0.2, sh.width + 1.0)
    if not front:
        raise ValueError("the wedge's section came out empty")
    tool = _common(o, _prism(o, sh, front, sh.f_lo - 1.0, sh.f_hi + 1.0), column)
    # Behind the edge (a wall that leans away, and the part buried in the wall) it runs the length of the edge,
    # held SHORT at each end. The sides of a moulded tab leave the edge a degree or two off square, so a back half
    # cut to the edge's exact length has its ends almost in the planes of the front half's sides: on the trim one
    # wedge built that way came back with five open edges in its mesh, as it did with the back half made from
    # the face's own root edge carried back; a twentieth of a millimetre over-long, it stood proud of the shelf's
    # sides above the underside and came back invalid. Held short, all seven of the trim's wedges fuse clean,
    # one after another. What it costs is a step 0.05 mm wide down each side behind the edge, where the front
    # half's lowest corner stands by itself: 0.01 mm² that check 10 once called a thin wall (its DUST_MM2).
    behind = _clip(poly, min(q[0] for q in poly) - 1.0, 0.2)
    if behind and sh.t_hi - sh.t_lo > 0.3:
        tool = _fuse(o, tool, _prism(o, sh, behind, sh.t_lo + SHORT, sh.t_hi - SHORT))
    return _fuse_sure(model.shape, tool)


def landing(model: LoadedModel, face_id: int, z: float) -> tuple[float, float, float]:
    """What the face would be joined to: (the nearest of it below the face, the furthest, how far down the column
    may run). Raises Blocked when part of the face has nothing under it, lands on a slope, or the feature below is
    too thin or too uneven to bury the column's foot in."""
    from layerwise.rules.geometry import face_tables
    mesh = model.mesh
    P = mesh.vertices[mesh.faces[face_tables(model).tris(face_id)]]
    C = P.mean(axis=1)
    pts = np.vstack([C] + [C + f * (P[:, k] - C) for f in (0.5, 0.95) for k in range(3)])
    pts[:, 2] -= 0.02                    # each from its own height: a moulded tab's underside is a degree off level
    down = np.tile([0.0, 0.0, -1.0], (len(pts), 1))
    loc, ray, tri = mesh.ray.intersects_location(pts, down, multiple_hits=True)
    dist = pts[ray][:, 2] - loc[:, 2] + 0.02 if len(loc) else np.zeros(0)
    first = np.full(len(pts), np.inf)
    second = np.full(len(pts), np.inf)
    slope = np.zeros(len(pts), dtype=bool)
    for r in range(len(pts)):
        sel = np.flatnonzero(ray == r)
        if len(sel) == 0:
            continue
        order = sel[np.argsort(dist[sel])]
        d = dist[order]
        first[r] = d[0]
        slope[r] = mesh.face_normals[tri[order[0]]][2] < 0.5
        deeper = d[d > d[0] + 1e-3]
        if len(deeper):
            second[r] = deeper[0]
    if np.isinf(first).any():
        raise Blocked(f"Part of this face has nothing below it to join to. {LEFT}")
    if slope.mean() > 0.03:
        raise Blocked(f"What lies below this face is a slope or the side of a wall, not a top to stand on. {LEFT}")
    gap_lo, gap_hi = float(first.min()), float(first.max())
    room = float(second.min()) - 0.1
    if room < gap_hi + 0.05:
        raise Blocked("What lies below this face is too thin or too uneven to join onto: the join would come out "
                      f"of its underside. {LEFT}")
    return gap_lo, gap_hi, min(gap_hi + BURY, room)


def _back_fill(model: LoadedModel, sh: _Shelf, gap: float, depth: float) -> list[tuple[float, float]] | None:
    """The (s, z) section that fills between the column and the wall it stands against, from the face down to the
    column's foot: None when the wall cannot be read here (too thin or curved along the edge: the column goes on
    alone). Raises Blocked when the wall behind has an opening the column would stand in front of."""
    hs, back, state = wall_profile(model, sh, max(gap - 0.05, STEP), 3.0 * sh.width + 6.0)
    if (state == 1).any():
        raise Blocked("A join here would stand in front of an opening in the wall behind it (a hole, a slot, a "
                      f"pocket or the end of the wall). {LEFT}")
    if (state == 2).any() or len(hs) == 0:
        return None
    pts = [(0.2, sh.z + PROUD), (0.2, sh.z - depth), (float(min(back[-1], 0.1)), sh.z - depth)]
    pts += [(float(min(back[i], 0.1)), sh.z - float(hs[i])) for i in range(len(hs) - 1, -1, -1)]
    pts.append((float(min(back[0], -0.05)), sh.z + PROUD))
    return pts


def build_join(model: LoadedModel, target: Target, params: dict) -> object:
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf
    o = _o()
    face = model.brep_face(int(target.data["face"]))
    if face is None:
        raise ValueError("the model has changed under this finding; run the checks again")
    z = float(target.data["z"])
    gap_lo, gap_hi, depth = landing(model, int(target.data["face"]), z)
    lift = gp_Trsf()
    lift.SetTranslation(o["gp_Vec"](0.0, 0.0, PROUD))
    raised = BRepBuilderAPI_Transform(face, lift, True).Shape()
    tool = o["BRepPrimAPI_MakePrism"](raised, o["gp_Vec"](0.0, 0.0, -(PROUD + depth))).Shape()
    # behind the edge the face hangs from: the first of its edges whose wall can be read. A wall that leans away
    # under the face would leave a slot between it and a column that comes straight down.
    # The flat under a round boss is held along the boss as well as along the wall, and under the boss's edge
    # there is nothing (the boss curves away): that reads as an opening, as it does for the wedge, and the next
    # edge is tried. The join is refused for an opening only when every edge it hangs from reads as one.
    opening, settled = None, False
    for d in [target.data, *target.data.get("alts", [])]:
        sh = _Shelf({**target.data, **d})
        if sh.t_hi - sh.t_lo <= 0.3:
            continue
        try:
            fill = _back_fill(model, sh, gap_lo, depth)
        except Blocked as exc:
            opening = opening or exc
            continue
        settled = True
        if fill is None:
            continue
        behind = _clip(fill, min(q[0] for q in fill) - 1.0, 0.2)
        if behind:
            # how far the fill stops short of the edge's ends: the wedge's own SHORT first. On the trim that left
            # one join of eight with a crack in its mesh, on the bowed wall beside it (0.15 short was worse, 0.4
            # no better); 0.3 mm WIDER than the edge came back clean. So that is the second way of building
            # it, and build_candidate takes the first way that adds no open edge to the mesh.
            short = JOIN_SHORT[min(int(params.get("_try", 0)), len(JOIN_SHORT) - 1)]
            tool = _fuse(o, tool, _prism(o, sh, behind, sh.t_lo + short, sh.t_hi - short))
        break
    if opening is not None and not settled:
        raise opening
    return _fuse_sure(model.shape, tool)


def shelf_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    sh = _Shelf(target.data)
    below = target.data.get("below")
    # no wedge where there is no edge long enough to stand one on, nor under a face with a window through it
    # when it can be joined instead (with nothing to join it to, the wedge stays on the card to say why not)
    can_wedge = bool(target.data.get("wedge", True)) and not (target.data.get("window") and below)
    # the join is the first choice where the face's twin stands under it (Paul's symmetry, 11/12/2026), where the
    # wedge would run into the feature below anyway, and where a wedge cannot be built
    join_first = bool(below) and (not can_wedge or below.get("twin") or below["gap"] <= sh.width)
    # with only the build plate under the face a support can stand on that: the first choice where no wedge can be
    # built (an edge too short to stand one on, a window through the face)
    plate = target.data.get("plate")
    support_first = bool(target.data.get("generic")) or (
        plate is not None and (not target.data.get("wedge", True) or bool(target.data.get("window"))))
    join_first = join_first and not target.data.get("generic")
    can_wedge = can_wedge and not (plate is not None and bool(target.data.get("window")))
    out: list[FixOption] = []
    if can_wedge:
        angle = FixParam("angle", "Slope", 45.0, 45.0, 70.0, 5.0, suffix="°", decimals=2)
        out.append(FixOption(
            "wedge", "Wedge underneath",
            f"A wedge fills in under this face: a flat slope from its outer edge down and back to the wall. "
            f"The face is {sh.width:.1f} mm out, so the slope lands at least that far down the wall, further "
            "where the wall leans away. It then prints as a chamfer with no support; the top of the shelf "
            "and its outline stay as they are.",
            build_wedge, params=[angle], recommended=not join_first and not support_first,
            note="If something clips under this face or slides against it, skip it and let the slicer "
                 "support it instead."))
    if below and not target.data.get("generic"):       # (a join carries ONE face of the solid down: see hang_geometry)
        out.append(FixOption(
            "join", "Join to the feature below",
            (f"This face's twin stands {below['gap']:.1f} mm straight below it (the part is symmetrical here). "
             if below.get("twin") else f"There is a feature {below['gap']:.1f} mm straight below this face. ")
            + "The face is carried straight down "
            "onto it and the two become one solid, so nothing hangs: it prints as a plain wall with no support. "
            "The face's outline is kept all the way down, with any opening through it left open.",
            build_join, recommended=join_first, tries=len(JOIN_SHORT),
            note="This fills the gap between the two features. If something has to pass or clip between them, "
                 "use the wedge or skip it."))
    if below or plate is not None:
        from layerwise.fix.supports import build_support
        layer, line = float(profile.layer_height_mm), float(profile.line_width_mm)
        side = FixParam("gap", "Side gap", 0.4, 0.2, 2.0, 0.1, decimals=2)
        if below:
            where = (f"A block of its own is stood between this face and {'its twin' if below.get('twin') else 'the feature'} "
                     f"{below['gap']:.1f} mm below it, with one layer of air ({layer:g} mm) under the face and one layer "
                     f"({layer:g} mm) over the feature below.")
        else:
            where = (f"A block of its own is stood on the build plate under this face, {plate:.1f} mm below it, with "
                     f"one layer of air ({layer:g} mm) under the face.")
        out.append(FixOption(
            "support", "Custom support",
            where + " The face prints resting on the block, and the block breaks away afterwards. The part itself "
            "is not changed.",
            lambda model, target, params: build_support(model, target, params, layer, line),
            params=[side], bodies=True, recommended=support_first,
            note="The block is a separate body in the exported file: keep it with the part when you slice. The "
                 "side gap is how far it stands clear of the walls beside it."))
    out.sort(key=lambda opt: not opt.recommended)
    return out
