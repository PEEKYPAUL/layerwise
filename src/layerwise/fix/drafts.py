"""Draft fixes: the options for check 05 (a planar wall tilted a few degrees off vertical).

Both use the kernel's own draft-angle operation (BRepOffsetAPI_DraftAngle): the wall is rotated about its
intersection with a horizontal "neutral" plane until it stands at the requested angle to vertical, and the
faces either side are re-trimmed to meet it. Pivoting on the top edge moves the bottom of the wall; pivoting on
the bottom edge moves the top. Material is added or removed as the lean demands; nothing else moves.

The kernel reads an angle of zero, or anything under about a hundredth of a degree, as "leave the face alone",
so vertical is asked for as 0.01° (STRAIGHT_DEG): 0.007 mm over a 40 mm wall, far under the 0.5° the check
looks for.

Fillets and chamfers around the wall (0.5.4, the complex draft part): the draft operation refuses a wall that
meets a fillet (tangent faces cannot be re-trimmed), and re-trimming a 45° chamfer along the moving edge gives
an invalid solid. So the fillets and chamfers touching the wall, and every blend they run into (the corner
patches where fillets meet, the chamfers and fillets beyond those), are first removed with the kernel's
defeaturing, which leaves sharp edges; the wall is straightened; then every removed fillet goes back on the edge
its two neighbours now share (one filleting pass, so the corner blends re-form), and every removed chamfer goes
back too. A feature on the wall's own bottom or top keeps its line on the flat face it sits on: the wall's edge has
moved, so the fillet or chamfer comes back bigger or smaller to meet it (Paul, 24/10/2026: "keep the starting
point, make the fillet smaller or bigger"); corner fillets between two walls keep their radius. The pivot is taken from the wall as it stands after the fillets
are gone (its true bottom or top edge), not from the band the check saw between them.

The kernel's history does not report the drafted face itself as modified, so faces are found again in the
result by geometry (same surface type, same normal, nearest centre), not through the history.

Data from the rule: faces (B-rep face indices), center, normal, z_lo, z_hi, deg, leans_in, and `edges`, what
the wall meets along its boundary (for the card's text; the fix finds the features again on the solid itself).

A wall that grows out of a freeform skin (the moulded trim, 11/12/2026, a training part: a rib end on its styled
surface) is beyond the draft operation: the skin would have to be re-trimmed against the turned wall, and the
kernel gives up, at the draft or when the fillets go back. When the kernel fails and the wall has such a
neighbour the option is refused in plain words and left as it is (clearance.Blocked, as a chamfer over a hole
is), instead of "the kernel could not build this option".
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.fix.base import FixOption, Target
from layerwise.fix.fillets import _edge_length, _edges, _items, _o, _static
from layerwise.model import LoadedModel
from layerwise.rules.base import PrinterProfile
from layerwise.rules.geometry import cylinders

STRAIGHT_DEG = 0.01
FILLET_MAX_R = 25.0            # a cylinder wider than this next to a wall is a curved wall, not a fillet
FILLET_MAX_COVER_DEG = 200.0   # a cylinder patch wrapping more than this is a hole or a boss, never a fillet
BLEND_MAX_AREA = 400.0         # a torus / sphere / spline patch this small between fillets is a corner blend
CHAMFER_NZ = (0.6, 0.8)        # a plane this far from vertical (about 45°) next to a wall is a chamfer
CHAMFER_MAX_W = 25.0           # wider than this it is a sloped face in its own right
MATCH_MM = 6.0                 # how far a face's centre may move and still be the same face
FILLET_SURFACES = ("cylinder", "torus", "sphere", "bspline", "bezier", "cone")


# ---- faces by geometry ------------------------------------------------------------------------------

def _bbox(face) -> tuple[np.ndarray, np.ndarray]:
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    bb = Bnd_Box()
    _static(BRepBndLib, "Add")(face, bb, False)
    lo, hi = bb.CornerMin(), bb.CornerMax()
    return np.array([lo.X(), lo.Y(), lo.Z()]), np.array([hi.X(), hi.Y(), hi.Z()])


def _face_bounds_z(faces) -> tuple[float, float]:
    lo, hi = math.inf, -math.inf
    for f in faces:
        a, b = _bbox(f)
        lo, hi = min(lo, a[2]), max(hi, b[2])
    return lo, hi


def _signature(face) -> tuple[int, np.ndarray, np.ndarray | None]:
    """(surface type, bbox centre, oriented plane normal or None)."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.TopAbs import TopAbs_REVERSED
    s = BRepAdaptor_Surface(face)
    lo, hi = _bbox(face)
    normal = None
    if s.GetType() == GeomAbs_Plane:
        d = s.Plane().Axis().Direction()
        normal = np.array([d.X(), d.Y(), d.Z()])
        if face.Orientation() == TopAbs_REVERSED:
            normal = -normal
    return int(s.GetType()), (lo + hi) / 2, normal


def _faces_of(o, shape) -> list:
    out = []
    ex = o["TopExp_Explorer"](shape, o["TopAbs_FACE"])
    while ex.More():
        out.append(_static(o["TopoDS"], "Face")(ex.Current()))
        ex.Next()
    return out


def _find(o, shape_faces: list, face) -> list:
    """The face(s) of the result that are this face: the same shape if it survived, else the nearest face of
    the same surface type (and, for a plane, the same way round) within MATCH_MM."""
    same = [f for f in shape_faces if f.IsSame(face)]
    if same:
        return same
    kind, centre, normal = _signature(face)
    best, best_d = None, MATCH_MM
    for f in shape_faces:
        k2, c2, n2 = _signature(f)
        if k2 != kind:
            continue
        if normal is not None and (n2 is None or float(normal @ n2) < 0.95):
            continue
        d = float(np.linalg.norm(c2 - centre))
        if d < best_d:
            best, best_d = f, d
    return [best] if best is not None else []


def _common_edges(o, faces_a: list, faces_b: list) -> list:
    ea = [e for f in faces_a for e in _edges(o, f)]
    eb = [e for f in faces_b for e in _edges(o, f)]
    return [e for e in ea if any(e.IsSame(x) for x in eb)]


# ---- the features round the wall ----------------------------------------------------------------------

class _TrimNetwork:
    """The fillet and chamfer faces touching the wall, grown through every blend they run into, and how to
    put each one back once the wall is straight."""

    def __init__(self, model: LoadedModel, wall_indices: list[int]) -> None:
        o = _o()
        self.o = o
        shape = model.shape
        self.all_faces = {i: model.brep_face(i) for i in model.faces}
        amap = o["AncestorMap"]()
        _static(o["TopExp"], "MapShapesAndAncestors")(shape, o["TopAbs_EDGE"], o["TopAbs_FACE"], amap)

        def index_of(face) -> int | None:
            for i, f in self.all_faces.items():
                if f.IsSame(face):
                    return i
            return None

        self.nbrs: dict[int, dict[int, float]] = {}

        def neighbours(i: int) -> dict[int, float]:
            """Neighbouring face index -> shared edge length."""
            if i in self.nbrs:
                return self.nbrs[i]
            out: dict[int, float] = {}
            for e in _edges(o, self.all_faces[i]):
                idx = amap.FindIndex(e)
                if idx == 0:
                    continue
                for nb in _items(o, amap.FindFromIndex(idx)):
                    j = index_of(nb)
                    if j is None or j == i:
                        continue
                    out[j] = out.get(j, 0.0) + _edge_length(o, e)
            self.nbrs[i] = out
            return out

        # Which cylinder faces are fillets: small radius, a partial wrap (holes and round bosses wrap fully)
        cover: dict[int, float] = {}
        self.concave: dict[int, bool] = {}
        for c in cylinders(model):
            for fid in np.unique(model.face_ids[c.tris]):
                cover[int(fid)] = c.coverage_deg
                self.concave[int(fid)] = bool(c.concave)

        def is_fillet(j: int) -> bool:
            info = model.faces[j]
            if info.surface == "cylinder":
                return (info.radius or 0) <= FILLET_MAX_R and cover.get(j, 360.0) <= FILLET_MAX_COVER_DEG
            if info.surface == "torus":
                return (info.radius or 0) <= FILLET_MAX_R
            return info.surface in FILLET_SURFACES and info.area <= BLEND_MAX_AREA

        def is_chamfer(j: int) -> bool:
            info = model.faces[j]
            if info.surface != "plane" or info.normal is None:
                return False
            nz = abs(float(info.normal[2]))
            if not (CHAMFER_NZ[0] < nz < CHAMFER_NZ[1]):
                return False
            longest = max(neighbours(j).values(), default=0.0)
            return longest > 0 and info.area / longest <= CHAMFER_MAX_W

        wall = set(wall_indices)
        is_feature = lambda j: j not in wall and (is_fillet(j) or is_chamfer(j))
        seeds = [j for i in wall_indices for j in neighbours(i) if is_feature(j)]
        removed: set[int] = set()
        frontier = list(dict.fromkeys(seeds))
        while frontier:
            j = frontier.pop()
            if j in removed:
                continue
            removed.add(j)
            frontier.extend(k for k in neighbours(j) if k not in removed and is_feature(k))
        self.removed = sorted(removed)

        # Each removed fillet proper (a cylinder or torus with a radius) and each chamfer goes back between its
        # two best neighbours: ("fillet", radius, a, b, convex) or ("chamfer", distance, a, b, convex)
        self.restore: list[tuple[str, float, int, int, bool]] = []
        seen = set()
        for j in self.removed:
            info = model.faces[j]
            ranked = sorted(((L, k) for k, L in neighbours(j).items() if k not in removed), reverse=True)
            if len(ranked) < 2:
                continue
            a, b = sorted((ranked[0][1], ranked[1][1]))
            if (a, b) in seen:
                continue
            if info.surface in ("cylinder", "torus") and info.radius:
                seen.add((a, b))
                self.restore.append(("fillet", float(info.radius), a, b, not self.concave.get(j, False)))
            elif is_chamfer(j):
                seen.add((a, b))
                width = info.area / ranked[0][0]                 # the strip's width across the long edge
                self.restore.append(("chamfer", width / math.sqrt(2.0), a, b, True))

    def level_of(self, model: LoadedModel, pair: tuple[int, int], wall: set[int], z_lo: float, z_hi: float) -> float | None:
        """The height of the flat face a feature sits on, when the feature lies between the wall itself and a
        horizontal face at the wall's bottom or top; None for anything else (a corner fillet, say)."""
        a, b = pair
        if a not in wall and b not in wall:
            return None
        other = b if a in wall else a
        info = model.faces[other]
        if info.surface != "plane" or info.normal is None or abs(float(info.normal[2])) < 0.99:
            return None
        z = float(_bbox(self.all_faces[other])[0][2])
        return z if min(abs(z - z_lo), abs(z - z_hi)) < 1.0 else None


def _resized(value: float, convex: bool, z_face: float, z_pivot: float, deg: float, leans_in: bool) -> float:
    """A fillet or chamfer's new size when its line on the flat face stays put and the wall's edge moves.

    The wall straightened about z_pivot moves its edge at z_face by (z_face - z_pivot) * tan(deg) along its outward
    normal for a wall that leans in (the other way for one that leans out). A concave fillet lives outside the
    wall, so an edge moving out eats into it; a convex fillet or chamfer lives inside, so the same move widens it.
    Never under 0.2 mm."""
    shift = (1.0 if leans_in else -1.0) * (z_face - z_pivot) * math.tan(math.radians(deg))
    return max(value + (shift if convex else -shift), 0.2)

    def describe(self, model: LoadedModel) -> str:
        radii = sorted({round(model.faces[j].radius, 1) for j in self.removed if model.faces[j].radius})
        n_ch = sum(1 for kind, *_ in self.restore if kind == "chamfer")
        bits = [f"R{r:g}" for r in radii]
        if n_ch:
            bits.append("chamfer" if n_ch == 1 else "chamfers")
        return ", ".join(bits) or "feature"


ANALYTIC = ("plane", "cylinder", "cone", "torus", "sphere")


def _freeform_neighbour(model: LoadedModel, target: Target) -> bool:
    """Does the wall share a real length of edge with a freeform face (a styled skin, not a small corner blend)?"""
    for e in target.data.get("edges") or []:
        info = model.faces.get(int(e["face"]))
        if info is None or info.surface in ANALYTIC:
            continue
        if info.surface not in FILLET_SURFACES or info.area > BLEND_MAX_AREA:
            return True
    return False


def _straighten(model: LoadedModel, target: Target, from_top: bool) -> object:
    from layerwise.fix.clearance import Blocked
    try:
        return _straighten_kernel(model, target, from_top)
    except Blocked:
        raise
    except Exception as exc:
        if _freeform_neighbour(model, target):
            deg = float(target.data["deg"])
            raise Blocked(f"This wall grows out of a freeform surface, which the kernel cannot re-trim against a "
                          f"turned wall, so it cannot be straightened here. A {deg:.0f}° lean prints without "
                          "trouble. Left as it is.") from exc
        raise


def _straighten_kernel(model: LoadedModel, target: Target, from_top: bool) -> object:
    from OCP.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
    from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
    o = _o()
    wall_idx = [int(i) for i in target.data["faces"]]
    wall = [model.brep_face(i) for i in wall_idx]
    if not wall or any(f is None for f in wall):
        raise ValueError("the wall's faces could not be found on the solid")
    shape = model.shape

    net = _TrimNetwork(model, wall_idx)
    restore: list[tuple[str, float, list, list]] = []
    if net.removed:
        op0 = o["BRepAlgoAPI_Defeaturing"]()
        op0.SetShape(shape)
        for j in net.removed:
            op0.AddFaceToRemove(net.all_faces[j])
        op0.SetRunParallel(False)
        op0.SetToFillHistory(True)
        op0.Build()
        if not op0.IsDone():
            raise ValueError(f"the kernel could not lift the {net.describe(model)} off this wall to straighten it")
        shape = op0.Shape()
        now = _faces_of(o, shape)
        wall = [g for f in wall for g in _find(o, now, f)]
        if not wall:
            raise ValueError("the wall disappeared when its fillets were removed")
        z_lo, z_hi = _face_bounds_z(wall)
        z_pivot = z_hi if from_top else z_lo
        deg, leans_in = float(target.data["deg"]), bool(target.data.get("leans_in", True))
        for kind, v, a, b, convex in net.restore:
            # A fillet or chamfer on the wall's own top or bottom keeps its line on the flat face: the wall's edge
            # moves, so the feature grows or shrinks to meet it (Paul, 24/10/2026)
            z_face = net.level_of(model, (a, b), set(wall_idx), z_lo, z_hi)
            if z_face is not None:
                v = _resized(v, convex, z_face, z_pivot, deg, leans_in)
            restore.append((kind, v, [g for g in _find(o, now, net.all_faces[a])], [g for g in _find(o, now, net.all_faces[b])]))
    else:
        z_lo, z_hi = float(target.data["z_lo"]), float(target.data["z_hi"])

    op = BRepOffsetAPI_DraftAngle(shape)
    up = gp_Dir(0, 0, 1)
    neutral = gp_Pln(gp_Pnt(0, 0, z_hi if from_top else z_lo), up)
    for f in wall:
        op.Add(f, up, math.radians(STRAIGHT_DEG), neutral, True)
        if not op.AddDone():
            op.Remove(f)
            raise ValueError("the kernel could not re-trim the faces next to this wall (a curved face in the way)")
    op.Build()
    if not op.IsDone():
        raise ValueError("the kernel could not rebuild the solid with this wall vertical")
    shape = op.Shape()
    if not restore:
        return shape

    # Put the features back: fillets in one pass (so corner blends re-form), then the chamfers
    for kind, maker, word in (("fillet", "BRepFilletAPI_MakeFillet", "fillets"), ("chamfer", "BRepFilletAPI_MakeChamfer", "chamfers")):
        todo = [(v, fa, fb) for k, v, fa, fb in restore if k == kind]
        if not todo:
            continue
        now = _faces_of(o, shape)
        mk = o[maker](shape)
        done: list = []
        for v, fa, fb in todo:
            ia = [g for f in fa for g in _find(o, now, f)]
            ib = [g for f in fb for g in _find(o, now, f)]
            for e in _common_edges(o, ia, ib):
                if not any(e.IsSame(x) for x in done):
                    mk.Add(v, e)
                    done.append(e)
        if not done:
            raise ValueError(f"the wall is vertical now but the edges for its {word} could not be found again")
        mk.Build()
        if not mk.IsDone():
            raise ValueError(f"the wall is vertical now but its {word} could not be put back")
        shape = mk.Shape()
    return shape


def build_from_top(model: LoadedModel, target: Target, params: dict) -> object:
    return _straighten(model, target, from_top=True)


def build_from_bottom(model: LoadedModel, target: Target, params: dict) -> object:
    return _straighten(model, target, from_top=False)


def _extent(target: Target) -> tuple[float, float]:
    """The wall's true bottom and top: the band the check saw, plus the fillet radius at either end (the band
    stops where the fillet starts; the straightening sees the wall with the fillets gone)."""
    z_lo, z_hi = float(target.data["z_lo"]), float(target.data["z_hi"])
    edges = target.data.get("edges") or []
    r_bot = max((float(e["radius"]) for e in edges if e.get("where") == "bottom" and e["kind"] == "fillet" and e.get("radius")), default=0.0)
    r_top = max((float(e["radius"]) for e in edges if e.get("where") == "top" and e["kind"] == "fillet" and e.get("radius")), default=0.0)
    return z_lo - r_bot, z_hi + r_top


def _meets(target: Target, from_top: bool) -> str:
    """One sentence on what the wall meets along its edges, from the check's record (empty if it has none), and
    what happens to a fillet on the moving end."""
    edges = target.data.get("edges") or []
    if not edges:
        return ""
    z_lo, z_hi = _extent(target)
    deg, leans_in = float(target.data["deg"]), bool(target.data.get("leans_in", True))
    z_pivot = z_hi if from_top else z_lo
    parts = []
    for where in ("bottom", "top", "side"):
        here = [e for e in edges if e.get("where") == where]
        if not here:
            continue
        words = []
        moving = where in ("bottom", "top") and abs((z_lo if where == "bottom" else z_hi) - z_pivot) > 1e-6
        z_face = z_lo if where == "bottom" else z_hi
        fil = sorted({round(float(e["radius"]), 1) for e in here if e["kind"] == "fillet" and e.get("radius")})
        if len(fil) == 1:
            r = fil[0]
            word = f"an R{r:g} fillet"
            if moving:
                convex = any(e.get("convex") for e in here if e["kind"] == "fillet")
                r2 = _resized(r, convex, z_face, z_pivot, deg, leans_in)
                word += f" (its line on the flat face stays put, so it comes back as R{r2:.2g})"
            words.append(word)
        elif fil:
            words.append(", ".join(f"R{r:g}" for r in fil) + " fillets" + (" (resized to keep their lines on the flat face)" if moving else ""))
        n_ch = sum(1 for e in here if e["kind"] == "chamfer")
        if n_ch:
            words.append(("a chamfer" if n_ch == 1 else f"{n_ch} chamfers") + (" (resized the same way)" if moving else ""))
        n_wall = sum(1 for e in here if e["kind"] == "wall")
        if n_wall:
            words.append("another drafted wall" if n_wall == 1 else f"{n_wall} other drafted walls")
        if not words and any(e["kind"] == "face" for e in here):
            words.append("a flat face")
        if words:
            place = {"bottom": "at the bottom", "top": "along the top", "side": "at the sides"}[where]
            parts.append(f"{' and '.join(words)} {place}")
    if not parts:
        return ""
    s = "Meets " + "; ".join(parts) + "."
    has_f = any(e["kind"] == "fillet" for e in edges)
    has_c = any(e["kind"] == "chamfer" for e in edges)
    if has_f and has_c:
        s += " The fillets and chamfers come off, the wall is straightened, and they go back at the same sizes."
    elif has_f:
        s += " The fillets come off, the wall is straightened, and they go back at the same radii."
    elif has_c:
        s += " The chamfer comes off, the wall is straightened, and it goes back at the same size."
    return s


def draft_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    leans_in = bool(target.data.get("leans_in", True))
    z_lo, z_hi = _extent(target)
    shift = (z_hi - z_lo) * math.tan(math.radians(float(target.data["deg"])))
    bottom_effect = "the bottom moves in" if leans_in else "the bottom moves out"
    top_effect = "the top moves out" if leans_in else "the top moves in"
    tail_b = _meets(target, from_top=False)
    tail_t = _meets(target, from_top=True)
    return [
        FixOption("bottom", "From the bottom edge",
                  f"The wall turns vertical about its bottom edge, which stays put: {top_effect} by about {shift:.2f} mm "
                  f"and the footprint on the plate is unchanged." + (f" {tail_b}" if tail_b else ""),
                  build_from_bottom, recommended=True),
        FixOption("top", "From the top edge",
                  f"The wall turns vertical about its top edge, which stays put: {bottom_effect} by about {shift:.2f} mm "
                  f"and the top face keeps its size." + (f" {tail_t}" if tail_t else ""),
                  build_from_top),
    ]
