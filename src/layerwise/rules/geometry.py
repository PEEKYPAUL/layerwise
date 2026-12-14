"""Shared geometry analysis, computed once per model and cached on it.

Everything here is pure numpy/trimesh. The rules ask for ceilings(), cylinders(), thickness() and
support_landing() and get the same answer whether the model came from STEP or STL; STEP just gets
better answers for cylinders because the B-rep faces are known.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import trimesh

from layerwise.model import LoadedModel
from layerwise.rules.base import connected_regions, region_centroid

PLATE_TOL = 0.05
CEILING_MIN_DEG = 80.0      # overhang angle (from vertical) at which a face counts as a flat ceiling
FLAT_CORE = 0.6             # a region bounded only by gentle bends is still a ceiling when this much of it is one flat
MAX_RAYS = 40000            # cap for the ray-cast analyses; bigger meshes are sampled
MAX_RAYS_SLOW = 1500        # the cap without embree: trimesh's pure-Python caster takes minutes past this


def has_embree() -> bool:
    """Whether trimesh found the embree ray engine (a frozen build missing it must still finish)."""
    import trimesh.ray
    return bool(trimesh.ray.has_embree)


def ray_cap() -> int:
    """How many rays the analyses may cast: the full cap with embree, a small sample without it."""
    return MAX_RAYS if has_embree() else MAX_RAYS_SLOW


def cached(model: LoadedModel, key: str, fn):
    if key not in model.cache:
        model.cache[key] = fn()
    return model.cache[key]


# ---------------------------------------------------------------- basics ----
def overhang_angle(model: LoadedModel) -> np.ndarray:
    """Per face, degrees from vertical for downward faces (0 = wall, 90 = flat ceiling); 0 for upward."""
    return cached(model, "overhang_angle",
                  lambda: np.degrees(np.arcsin(np.clip(-model.mesh.face_normals[:, 2], 0.0, 1.0))))


def on_plate(model: LoadedModel) -> np.ndarray:
    def f():
        vz = model.mesh.vertices[:, 2][model.mesh.faces]
        return (model.mesh.face_normals[:, 2] < 0) & (vz.max(axis=1) <= PLATE_TOL)
    return cached(model, "on_plate", f)


class FaceTables:
    """Which triangles belong to each B-rep face, and which triangles of other faces touch it, looked up in
    constant time. (Asking the whole mesh `face_ids == f` for every corner of every bridge was a third of check
    02 on a 90,000 triangle part.)"""

    def __init__(self, model: LoadedModel) -> None:
        fid = np.asarray(model.face_ids)
        n = int(fid.max()) + 2 if len(fid) else 1
        self._order = np.argsort(fid, kind="stable")
        self._start = np.searchsorted(fid[self._order], np.arange(n))
        adj = np.asarray(model.mesh.face_adjacency)
        cross = fid[adj[:, 0]] != fid[adj[:, 1]]
        own = np.concatenate([fid[adj[cross, 0]], fid[adj[cross, 1]]])
        other = np.concatenate([adj[cross, 1], adj[cross, 0]])
        o = np.argsort(own, kind="stable")
        self._nbr = other[o]
        self._nbr_start = np.searchsorted(own[o], np.arange(n))

    def tris(self, f: int) -> np.ndarray:
        return self._order[self._start[f]:self._start[f + 1]]

    def touching(self, f: int) -> np.ndarray:
        """Triangles of other faces that share an edge with face f."""
        return self._nbr[self._nbr_start[f]:self._nbr_start[f + 1]]


def face_tables(model: LoadedModel) -> FaceTables:
    return cached(model, "face_tables", lambda: FaceTables(model))


def downward(model: LoadedModel) -> np.ndarray:
    """Faces that are not clearly facing up (vertical walls included)."""
    return model.mesh.face_normals[:, 2] < 1e-4


# -------------------------------------------------------------- ceilings ----
@dataclass
class Ceiling:
    tris: np.ndarray
    z: float
    area: float
    centroid: np.ndarray
    anchored: np.ndarray        # (k, 2, 3) boundary segments with material going down beside them
    free: np.ndarray            # (m, 2, 3) boundary segments with nothing below
    kind: str                   # "bridge" (anchored both ends), "cantilever" (one side), "island" (none)
    span: float | None          # free span of the bridge in mm, None unless kind == "bridge"
    axis: np.ndarray | None     # bridging direction (unit XY vector) for a bridge; None for a corner bridge
    reach: float = 0.0          # farthest any point of the ceiling is from an anchored edge, mm
    corner: bool = False        # a bridge anchored on edges that meet at an angle rather than opposite ones
    free_nbr: np.ndarray | None = None      # (m,) the neighbouring triangle across each free segment
    anchored_nbr: np.ndarray | None = None  # (k,) the same for the anchored segments


def point_segment_distance(pts: np.ndarray, segs: np.ndarray) -> np.ndarray:
    """Distance from each 2D point (n, 2) to the nearest of the 2D segments (m, 2, 2)."""
    a, b = segs[:, 0, :], segs[:, 1, :]
    ab = b - a
    ab2 = np.maximum((ab * ab).sum(axis=1), 1e-12)
    ap = pts[:, None, :] - a[None, :, :]                        # (n, m, 2)
    t = np.clip((ap * ab[None, :, :]).sum(axis=2) / ab2[None, :], 0.0, 1.0)
    closest = a[None, :, :] + t[:, :, None] * ab[None, :, :]
    d = np.linalg.norm(pts[:, None, :] - closest, axis=2)
    return d.min(axis=1)


def _between_anchors(pts: np.ndarray, anchored: np.ndarray) -> bool:
    """True when the ceiling lies inside the convex hull of its anchored edges, so a printed line can run from
    one anchored edge to another across it (the corner filler where a round hole lands on a square opening:
    Paul's sample part, 22/10/2026). A flange hanging off a boss, or a balcony outside a corner, fails this."""
    hull_pts = anchored[:, :, :2].reshape(-1, 2)
    if len(hull_pts) < 3:
        return False
    try:
        from scipy.spatial import Delaunay
        tri = Delaunay(hull_pts)
    except Exception:
        return False                                          # collinear anchors: one straight edge
    inside = tri.find_simplex(pts) >= 0
    return bool(inside.mean() >= 0.9)


def ceilings(model: LoadedModel) -> list[Ceiling]:
    return cached(model, "ceilings", lambda: _ceilings(model))


# -------------------------------------------------- undersides held up ----
SUPPORT_GAP_MM = 0.35       # the most air between an underside and the top under it for that top to hold it up: one
                            # layer at the thickest layer the app offers (0.3 mm), and a little
HELD_REACH_MM = 1.0         # how far any of the underside may be from a place that is held (the side gap a support
                            # body keeps from the wall beside it leaves a strip this side of that)
HELD_GRID_MM = 0.5          # the spacing of the places an underside is tested at
HELD_LIP_MM = 2.0           # a place the support does not reach is still held within this of an edge that is anchored
HELD_MAX_POINTS = 6000


@dataclass
class Held:
    """A flat underside with a top a layer under it: a custom support modelled as a body of its own (check 08:
    "model it as a solid body with a 0.2 mm gap"), or the part itself a layer away. It prints resting on that top
    and breaks away from it, so it is not a ceiling to bridge, hang or support (Paul, 14/12/2026: the Custom
    support option of Scan and Fix puts such a body under a cantilever; without this the checks would call the
    face a cantilever still and the body's own underside an unsupported ceiling)."""
    tris: np.ndarray
    z: float
    area: float
    centroid: np.ndarray
    gap: float                  # mm of air under it (the median over the places tested)
    on: np.ndarray | None = None  # some of the triangles it rests on


def held_undersides(model: LoadedModel) -> list[Held]:
    ceilings(model)                                     # the one pass that sorts every flat underside
    return model.cache.get("held_undersides", [])


def support_bodies(model: LoadedModel) -> np.ndarray:
    """Per triangle: is it part of a support body? That is a body of its own, apart from the part (the biggest
    body of the mesh), with an underside resting a layer above a top or with a face of another body resting a
    layer above it (a support standing on the build plate has no gap of its own underneath): the block the Custom
    support option stands under a face, or one the user modelled in CAD. It is thrown away after the print, so it only has to stand:
    check 10 does not measure it for strength (on the trim, 14/12/2026, ten blocks under tabs 1 to 5 mm wide
    added 1,000 mm² of "marginal wall")."""
    def f():
        mesh = model.mesh
        out = np.zeros(len(mesh.faces), dtype=bool)
        held = held_undersides(model)
        if not held:
            return out
        bodies = connected_regions(model, np.ones(len(mesh.faces), dtype=bool))      # biggest first
        if len(bodies) < 2:
            return out
        label = np.zeros(len(mesh.faces), dtype=int)
        for i, tris in enumerate(bodies):
            label[tris] = i
        mine = {int(label[h.tris[0]]) for h in held}
        under = {int(label[t]) for h in held if h.on is not None for t in h.on if label[t] != label[h.tris[0]]}
        for i in (mine | under) - {0}:
            out[bodies[i]] = True
        return out
    return cached(model, "support_bodies", f)


def _grid_points(P: np.ndarray, spacing: float, cap: int) -> np.ndarray:
    """Points spread over triangles P (k, 3, 3), about `spacing` apart, at least one a triangle, `cap` at most."""
    edge = np.linalg.norm(np.roll(P, -1, axis=1) - P, axis=2).max(axis=1)
    while True:
        n = np.clip(np.ceil(edge / spacing).astype(int), 1, 60)
        if int((n * (n + 1) // 2).sum()) <= cap or spacing > 50.0:
            break
        spacing *= 1.5
    out = []
    for k in np.unique(n):
        sel = P[n == k]
        i, j = np.meshgrid(np.arange(k), np.arange(k), indexing="ij")
        keep = i + j <= k - 1
        u = (i[keep] + 1.0 / 3.0) / k
        v = (j[keep] + 1.0 / 3.0) / k
        w = 1.0 - u - v
        out.append((sel[:, None, 0, :] * w[None, :, None] + sel[:, None, 1, :] * u[None, :, None]
                    + sel[:, None, 2, :] * v[None, :, None]).reshape(-1, 3))
    return np.vstack(out)


def _air_under(model: LoadedModel, pts: np.ndarray, landed: bool = False):
    """For each point just under a downward face: how far straight down the nearest top is (inf when what is
    under it is not a top, or nothing is). With `landed`, also the triangle each lands on (-1 for none)."""
    mesh = model.mesh
    origins = pts - np.array([0.0, 0.0, 1e-3])
    gap = np.full(len(pts), np.inf)
    on = np.full(len(pts), -1, dtype=np.int64)
    try:
        loc, ray, tri = mesh.ray.intersects_location(origins, np.tile([0.0, 0.0, -1.0], (len(pts), 1)),
                                                     multiple_hits=False)
    except Exception:
        return (gap, on) if landed else gap
    if len(ray):
        top = mesh.face_normals[tri][:, 2] > 0.5
        gap[ray[top]] = origins[ray[top], 2] - loc[top, 2] + 1e-3
        on[ray[top]] = tri[top]
    return (gap, on) if landed else gap


def _held_gap(model: LoadedModel, tris: np.ndarray) -> tuple[float, np.ndarray, np.ndarray] | None:
    """(the air under a flat underside, the triangles it rests on, the places of it the top below does not reach)
    when a top a layer below holds some of it up, else None. With no place out of reach, all of it is held; the
    caller decides about the rest (a strip beside the wall the face hangs from is held by the wall)."""
    mesh = model.mesh
    P = mesh.vertices[mesh.faces[tris]]
    C = P.mean(axis=1)
    quick = np.vstack([C] + [C + 0.6 * (P[:, k] - C) for k in range(3)])       # most undersides: nothing near
    if not (_air_under(model, quick) <= SUPPORT_GAP_MM).any():
        return None
    pts = _grid_points(P, HELD_GRID_MM, HELD_MAX_POINTS)
    gap, on = _air_under(model, pts, landed=True)
    held = gap <= SUPPORT_GAP_MM
    if not held.any():
        return None
    if not held.all():
        from scipy.spatial import cKDTree
        far, _ = cKDTree(pts[held][:, :2]).query(pts[~held][:, :2])
        # (the places tested are a grid: on a big face they are further apart than half a millimetre, and the
        # distance from an unheld place to the nearest held one is that much coarser)
        coarse = math.sqrt(float(model.mesh.area_faces[tris].sum()) / max(len(pts), 1))
        out_of_reach = pts[~held][far > HELD_REACH_MM + max(coarse, HELD_GRID_MM)]
        if len(out_of_reach) > 0.5 * len(pts):
            return None                                   # most of it has nothing under it: not a held face
        return float(np.median(gap[held])), np.unique(on[held]), out_of_reach
    return float(np.median(gap[held])), np.unique(on[held]), np.zeros((0, 3))       # (all the triangles: a support can be several bodies)


def _ceilings(model: LoadedModel) -> list[Ceiling]:
    mesh = model.mesh
    mask = (overhang_angle(model) >= CEILING_MIN_DEG) & ~on_plate(model)
    # A fillet's last sliver before it meets a wall is nearly flat too; that belongs to rule 03, not here
    for cyl in cylinders(model):
        mask[cyl.tris] = False
    adj, adj_edges, faces, V = mesh.face_adjacency, mesh.face_adjacency_edges, mesh.faces, mesh.vertices
    face_zmin = grounded = None                      # per B-rep face (STEP models only)
    if model.face_ids is not None and len(model.face_ids) == len(faces):
        fid = model.face_ids
        tri_zmin = V[faces][:, :, 2].min(axis=1)
        face_zmin = np.full(int(fid.max()) + 1, np.inf)             # the lowest point of each face
        np.minimum.at(face_zmin, fid, tri_zmin)
        # A face is grounded when something it touches runs on below its own lowest point (a fillet into the wall
        # under it, a gusset onto its wall), when its foot stands on a floor (a gusset that comes down exactly
        # onto a window's sill), or when it reaches the plate. A wedge hanging under the front of a shelf ends on
        # its own bottom edge with nothing below: it is not grounded, and it anchors nothing.
        below = np.full(len(face_zmin), np.inf)
        cross = fid[adj[:, 0]] != fid[adj[:, 1]]
        a, b = adj[cross, 0], adj[cross, 1]
        np.minimum.at(below, fid[a], face_zmin[fid[b]])      # the neighbouring FACE's lowest point: a fillet that
        np.minimum.at(below, fid[b], face_zmin[fid[a]])      # leaves tangent drops a hundredth in its first facet
        stands = np.zeros(len(face_zmin), dtype=bool)
        nz = mesh.face_normals[:, 2]
        for one, other in ((a, b), (b, a)):
            floor = (nz[other] > 0.5) & (tri_zmin[other] <= face_zmin[fid[one]] + 0.02)
            stands[fid[one][floor]] = True
        grounded = (below < face_zmin - 0.002) | stands | (face_zmin <= float(V[:, 2].min()) + PLATE_TOL)
    out: list[Ceiling] = []
    held: list[Held] = []
    model.cache["held_undersides"] = held
    for tris in connected_regions(model, mask):
        area = float(mesh.area_faces[tris].sum())
        if area < 1.0:
            continue
        air = _held_gap(model, tris)
        if air is not None and len(air[2]) == 0:
            # a top a layer under all of it (a support body): it rests on that, it is no ceiling
            held.append(Held(tris, float(V[faces[tris]][:, :, 2].mean()), area, region_centroid(model, tris), air[0], air[1]))
            continue
        inset = np.zeros(len(faces), dtype=bool)
        inset[tris] = True
        a_in, b_in = inset[adj[:, 0]], inset[adj[:, 1]]
        rows = np.flatnonzero(a_in ^ b_in)
        if len(rows) == 0:
            continue
        if float(mesh.face_adjacency_angles[rows].max()) < math.radians(30):
            # Bounded only by gentle bends: part of a curved surface, not a ceiling... unless most of it is one
            # flat face whose edges are rounded off (the underside of a moulded tab with a fillet all round it:
            # the second training part, 14/12/2026, had a dozen of these read as "overhang 89 degrees", flagged
            # red with nothing the fixer could offer). Flat means: most of its area faces one way to within 3°.
            nrm = mesh.face_normals[tris]
            w = mesh.area_faces[tris]
            mean = (nrm * w[:, None]).sum(axis=0)
            mean /= max(float(np.linalg.norm(mean)), 1e-12)
            core = float(w[nrm @ mean > math.cos(math.radians(3.0))].sum())
            if core < 1.0 or core < FLAT_CORE * area:
                continue
        other = np.where(a_in[rows], adj[rows, 1], adj[rows, 0])
        edges = adj_edges[rows]
        of = faces[other]
        in_edge = (of[:, :, None] == edges[:, None, :]).any(axis=2)
        third = of[~in_edge] if (~in_edge).sum(axis=1).min(initial=1) == 1 else None
        z_ceiling = float(V[faces[tris]][:, :, 2].mean())
        segs = V[edges]
        # Does the neighbour go DOWN from this edge? Measured from the edge's own height, not from the ceiling's
        # mean: a moulded underside is half a degree off level, which over 8 mm is more than the 0.02 mm asked
        # for, so every edge on the low side of a tilted face read as held up, and a block hanging from the wall
        # by one edge read as a 6 mm bridge between its own rounded sides (the second training part: passed
        # green, and Paul's arrow on it).
        edge_z = segs[:, :, 2].min(axis=1)
        if third is not None and len(third) == len(rows):
            goes_down = V[third, 2] < edge_z - 0.02
        else:
            goes_down = np.zeros(len(rows), dtype=bool)
        # A rounded corner at the end of a ceiling leaves it tangent: the fillet's first facet drops a hundredth
        # of a millimetre, so the edge read as free, and the top of every window with filleted corners as a
        # ceiling with nothing under any edge (Paul's filter housing, 10/12/2026: 60 "unsupported ceilings" that
        # were bridges between their corners). A neighbour that faces down and whose own face runs on down is
        # material beside the edge all the same. A round-over that climbs away from the ceiling does not qualify.
        # And a neighbour that slopes down under the ceiling's edge only anchors it when that slope stands on
        # something: the tutorial bracket's shelf read as a bridge between its wall fillet and the wedge hanging
        # under its front edge.
        if face_zmin is not None:
            slope = mesh.face_normals[other][:, 2] < -0.5
            if slope.any():
                ids = model.face_ids[other[slope]]
                goes_down[slope] = (goes_down[slope] | (face_zmin[ids] < edge_z[slope] - 0.2)) & grounded[ids]
        anchored, free = segs[goes_down], segs[~goes_down]
        anchored_nbr, free_nbr = other[goes_down], other[~goes_down]
        if air is not None and len(anchored) and float(
                point_segment_distance(air[2][:, :2], anchored[:, :, :2]).max()) < HELD_LIP_MM:
            # a support holds most of it, and what the support does not reach is a strip beside the wall it hangs
            # from (the support stands a side gap clear of that wall, and of a boss in its way): held all the same
            held.append(Held(tris, z_ceiling, area, region_centroid(model, tris), air[0], air[1]))
            continue

        centroid = region_centroid(model, tris)
        pts = V[np.unique(faces[tris])][:, :2]
        c = pts.mean(axis=0)
        _, _, vt = np.linalg.svd(pts - c, full_matrices=False)
        kind, span, axis = ("island" if len(anchored) == 0 else "cantilever"), None, None
        if len(anchored):
            mids = anchored.mean(axis=1)[:, :2]
            for e in vt:
                proj = (pts - c) @ e
                lo, hi = float(proj.min()), float(proj.max())
                ext = hi - lo
                if ext < 1e-6:
                    continue
                pm = (mids - c) @ e
                low, high = pm < lo + 0.2 * ext, pm > hi - 0.2 * ext
                if low.any() and high.any():
                    s = max(float(pm[high].min() - pm[low].max()), 0.0)
                    if span is None or s < span:
                        kind, span, axis = "bridge", s, e
        reach, corner = 0.0, False
        if len(anchored):
            # The far point of a coarse rectangle is never a vertex when every corner touches an anchor (a lip
            # closed at both ends read as reach 0): sample the free edges and the triangle centres as well
            extra = [mesh.triangles_center[tris][:, :2]]
            if len(free):
                d = free[:, 1, :2] - free[:, 0, :2]
                n = np.maximum((np.linalg.norm(d, axis=1) / 2.0).astype(int), 1)
                for (a, b), k in zip(free[:, :, :2], n):
                    f = np.linspace(0.0, 1.0, k + 2)[1:-1]
                    extra.append(a + f[:, None] * (b - a))
            reach_pts = np.vstack([pts, *extra])
            reach = float(point_segment_distance(reach_pts, anchored[:, :, :2]).max())
            if kind == "cantilever" and _between_anchors(pts, anchored):
                # anchored on edges that meet at an angle: lines run from one to the other, so it bridges;
                # the span a straight bridge would need to reach the same far point is twice the reach
                kind, span, axis, corner = "bridge", 2.0 * reach, None, True
        out.append(Ceiling(tris, z_ceiling, area, centroid, anchored, free, kind, span, axis, reach, corner,
                           free_nbr, anchored_nbr))
    out.sort(key=lambda cl: -cl.area)
    return out


# ------------------------------------------------------------- cylinders ----
@dataclass
class Cylinder:
    tris: np.ndarray
    axis: np.ndarray            # unit direction
    center: np.ndarray          # a point on the axis (mid-length)
    radius: float
    concave: bool               # normals point at the axis: a hole or an internal fillet
    coverage_deg: float         # how much of the circle the patch covers
    length: float               # extent along the axis
    area: float
    source: str                 # "brep" or "fit"

    @property
    def diameter(self) -> float:
        return 2.0 * self.radius

    @property
    def horizontal(self) -> bool:
        return abs(float(self.axis[2])) < math.sin(math.radians(5))

    @property
    def vertical(self) -> bool:
        return abs(float(self.axis[2])) > math.cos(math.radians(5))

    @property
    def is_hole(self) -> bool:
        return self.concave and self.coverage_deg >= 300.0


def cylinders(model: LoadedModel) -> list[Cylinder]:
    return cached(model, "cylinders", lambda: (_cylinders_brep(model) if model.kind == "brep" else _cylinders_mesh(model)))


def boundary_dihedral(mesh: trimesh.Trimesh, tris: np.ndarray) -> float:
    """Length-weighted mean dihedral angle (degrees) across the boundary of a patch of triangles: near zero where
    the patch is tangent to its surroundings (a fillet), near 90 where it meets them square (the wall of a hole,
    a slot or a pocket). The end caps of a fillet meet square too, but they are short and barely weigh."""
    inset = np.zeros(len(mesh.faces), dtype=bool)
    inset[tris] = True
    adj = mesh.face_adjacency
    rows = np.flatnonzero(inset[adj[:, 0]] ^ inset[adj[:, 1]])
    if len(rows) == 0:
        return 0.0
    e = mesh.face_adjacency_edges[rows]
    length = np.linalg.norm(mesh.vertices[e[:, 0]] - mesh.vertices[e[:, 1]], axis=1)
    ang = np.degrees(mesh.face_adjacency_angles[rows])
    return float(np.average(ang, weights=np.maximum(length, 1e-9)))


@dataclass
class Slot:
    """An obround hole: two concave half-cylinders of one radius on parallel axes, their arcs facing away from
    each other, joined by flat sides (Paul's cowl, 29/10/2026: check 03 had been calling each end a fillet)."""
    tris: np.ndarray
    axis: np.ndarray            # unit direction, along the slot
    center: np.ndarray          # midway between the two arc centres, mid-length
    radius: float               # of the arcs: the slot's width is 2 r
    length: float               # along the axis
    across: np.ndarray          # unit vector from one arc centre to the other (perpendicular to the axis)
    spacing: float              # distance between the arc centres: the slot is spacing + 2 r long
    area: float

    @property
    def width(self) -> float:
        return 2.0 * self.radius

    @property
    def long(self) -> float:
        return self.spacing + 2.0 * self.radius


def slots(model: LoadedModel) -> list[Slot]:
    return cached(model, "slots", lambda: _slots(model))


def _slots(model: LoadedModel) -> list[Slot]:
    mesh = model.mesh
    cyls = [c for c in cylinders(model) if c.concave and 120.0 <= c.coverage_deg <= 240.0 and c.radius <= 25.0]
    out: list[Slot] = []
    used: set[int] = set()
    for i, a in enumerate(cyls):
        if i in used:
            continue
        for j in range(i + 1, len(cyls)):
            b = cyls[j]
            if j in used or abs(float(a.axis @ b.axis)) < 0.995 or abs(a.radius - b.radius) > 0.05:
                continue
            off = b.center - a.center
            along = float(off @ a.axis)
            perp = off - along * a.axis
            d = float(np.linalg.norm(perp))
            if d < 0.2 or d > 20.0 * a.radius or abs(along) > (a.length + b.length) / 2.0 + 0.5:
                continue
            e = perp / d
            # Each arc bulges away from the other (its triangles sit on the far side of its own axis)
            ca = mesh.triangles_center[a.tris].mean(axis=0) - a.center
            cb = mesh.triangles_center[b.tris].mean(axis=0) - b.center
            if float(ca @ e) > -0.3 * a.radius or float(cb @ e) < 0.3 * a.radius:
                continue
            tris = np.concatenate([a.tris, b.tris])
            v = mesh.vertices[np.unique(mesh.faces[tris])] @ a.axis
            out.append(Slot(tris, a.axis.copy(), (a.center + b.center) / 2.0, float(a.radius), float(v.max() - v.min()),
                            e, d, float(a.area + b.area)))
            used.update((i, j))
            break
    return out


def _perp_basis(axis: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    helper = np.array([1.0, 0.0, 0.0]) if abs(axis[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    e1 = np.cross(axis, helper)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(axis, e1)
    return e1, e2


def _describe_patch(mesh: trimesh.Trimesh, tris: np.ndarray, axis: np.ndarray, center: np.ndarray, radius: float, source: str) -> Cylinder:
    """Fill in concavity, coverage and length for a patch with a known axis and radius."""
    e1, e2 = _perp_basis(axis)
    cen = mesh.triangles_center[tris]
    nrm = mesh.face_normals[tris]
    w = mesh.area_faces[tris]
    rel = cen - center
    radial = rel - np.outer(rel @ axis, axis)
    concave = float(np.average(np.einsum("ij,ij->i", radial, nrm), weights=w)) < 0
    ang = np.degrees(np.arctan2(radial @ e2, radial @ e1))
    bins = np.unique(np.floor((ang + 180.0) / 10.0).astype(int))
    coverage = float(len(bins) * 10.0)
    vproj = mesh.vertices[np.unique(mesh.faces[tris])] @ axis
    length = float(vproj.max() - vproj.min())
    mid = center + axis * float(((rel @ axis).min() + (rel @ axis).max()) / 2)
    return Cylinder(tris, axis, mid, float(radius), bool(concave), coverage, length, float(w.sum()), source)


def _cylinders_brep(model: LoadedModel) -> list[Cylinder]:
    mesh = model.mesh
    assert model.face_ids is not None
    groups: dict[tuple, list[int]] = {}
    for fid, info in model.faces.items():
        if info.surface != "cylinder" or info.axis is None or info.radius is None:
            continue
        ax = info.axis / np.linalg.norm(info.axis)
        if ax[np.argmax(np.abs(ax))] < 0:
            ax = -ax
        foot = info.location - ax * float(info.location @ ax)      # closest point of the axis to the origin
        key = (round(float(info.radius), 3), *np.round(ax, 3), *np.round(foot, 2))
        groups.setdefault(key, []).append(fid)
    out: list[Cylinder] = []
    for key, fids in groups.items():
        tris = np.flatnonzero(np.isin(model.face_ids, fids))
        if len(tris) == 0:
            continue
        radius = key[0]
        axis = np.array(key[1:4], dtype=float)
        axis /= np.linalg.norm(axis)
        center = np.array(key[4:7], dtype=float)
        out.append(_describe_patch(mesh, tris, axis, center, radius, "brep"))
    out.sort(key=lambda c: -c.area)
    return out


def fit_cylinder(mesh: trimesh.Trimesh, tris: np.ndarray):
    """Least-squares cylinder through a patch. Returns (axis, center, radius, axis_resid, radial_resid) or None."""
    if len(tris) < 6:
        return None
    N = mesh.face_normals[tris]
    w = np.sqrt(mesh.area_faces[tris])
    _, s, vt = np.linalg.svd(N * w[:, None], full_matrices=False)
    axis = vt[-1]
    axis_resid = float(np.average(np.abs(N @ axis), weights=w))
    e1, e2 = _perp_basis(axis)
    C = mesh.triangles_center[tris]
    P = np.column_stack([C @ e1, C @ e2])
    A = np.column_stack([P[:, 0], P[:, 1], np.ones(len(P))])
    b = -(P[:, 0] ** 2 + P[:, 1] ** 2)
    try:
        sol, *_ = np.linalg.lstsq(A * w[:, None], b * w, rcond=None)
    except np.linalg.LinAlgError:
        return None
    cx, cy = -sol[0] / 2, -sol[1] / 2
    r2 = cx * cx + cy * cy - sol[2]
    if r2 <= 1e-9:
        return None
    r = math.sqrt(r2)
    d = np.hypot(P[:, 0] - cx, P[:, 1] - cy)
    radial_resid = float(np.average(np.abs(d - r), weights=w)) / r
    center = cx * e1 + cy * e2 + axis * float(np.mean(C @ axis))
    return axis, center, r, axis_resid, radial_resid


def _cylinders_mesh(model: LoadedModel) -> list[Cylinder]:
    mesh = model.mesh
    adj = mesh.face_adjacency
    ang = mesh.face_adjacency_angles
    curved = (ang > math.radians(0.5)) & (ang < math.radians(40))
    flat = ang <= math.radians(0.5)
    cand = np.zeros(len(mesh.faces), dtype=bool)
    cand[adj[curved].ravel()] = True
    out: list[Cylinder] = []
    for tris in connected_regions(model, cand, edge_ok=curved | flat):
        if len(tris) < 8:
            continue
        fit = fit_cylinder(mesh, tris)
        if fit is None:
            continue
        axis, center, r, a_res, r_res = fit
        # prune triangles that do not belong to this cylinder (planar run-ons, tangent neighbours) and refit
        ok = True
        for _ in range(2):
            rel = mesh.triangles_center[tris] - center
            radial = rel - np.outer(rel @ axis, axis)
            dist = np.linalg.norm(radial, axis=1)
            nrm = mesh.face_normals[tris]
            align = np.abs(np.einsum("ij,ij->i", radial, nrm)) / np.maximum(dist, 1e-9)
            keep = (np.abs(nrm @ axis) < 0.2) & (np.abs(dist - r) < 0.08 * r + 0.05) & (align > 0.95)
            if keep.sum() < 6:
                ok = False
                break
            tris = tris[keep]
            fit = fit_cylinder(mesh, tris)
            if fit is None:
                ok = False
                break
            axis, center, r, a_res, r_res = fit
        if not ok or a_res > 0.15 or r_res > 0.08 or r < 0.5:
            continue
        cyl = _describe_patch(mesh, tris, axis, center, r, "fit")
        if cyl.coverage_deg < 60:
            continue
        out.append(cyl)
    out.sort(key=lambda c: -c.area)
    return out


# ------------------------------------------------------------------ rays ----
def _ray_sample(model: LoadedModel) -> np.ndarray:
    """Indices of the faces we cast rays from: all of them, or an area-weighted sample for big meshes."""
    def f():
        n = len(model.mesh.faces)
        cap = ray_cap()
        if n <= cap:
            return np.arange(n)
        rng = np.random.default_rng(42)
        p = model.mesh.area_faces / model.mesh.area_faces.sum()
        return np.unique(rng.choice(n, size=cap, replace=False, p=p))
    return cached(model, "ray_sample", f)


THICKNESS_SAMPLES = (0.1, 0.3, 0.5, 0.7, 0.9)   # positions along a face's longest edge, plus the centroid
FACING_BACK = 0.5                                # cos 60°: the far surface has to face back at the ray to be a wall
LAYER_FACE_NZ = 0.7                              # |nz| above this: a floor or roof, judged in layers as well
IN_PLANE_MIN_H = 0.3                             # horizontal part of the normal below this: no in-plane direction
ELEPHANT_FOOT_MM = 0.5                           # bottom-edge chamfers this low are the first layers, not floors


def _sample_points(mesh, idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Several ray origins per face, spread along its longest edge and nudged towards the opposite vertex.
    STL exports tessellate curved surfaces into slivers tens of millimetres long and a few hundredths wide;
    one ray at the centroid would paint the whole sliver with whatever it found there.

    Returns (points, face_of_point)."""
    tri = mesh.vertices[mesh.faces[idx]]                       # (k, 3, 3)
    edge = np.linalg.norm(np.roll(tri, -1, axis=1) - tri, axis=2)   # edge i runs from vertex i to i+1
    longest = edge.argmax(axis=1)
    k = np.arange(len(idx))
    u = tri[k, longest]
    v = tri[k, (longest + 1) % 3]
    w = tri[k, (longest + 2) % 3]
    pts = [mesh.triangles_center[idx]]
    for s in THICKNESS_SAMPLES:
        pts.append(((1.0 - s) * u + s * v) * 0.94 + w * 0.06)
    pts = np.concatenate(pts)
    owner = np.tile(np.arange(len(idx)), len(THICKNESS_SAMPLES) + 1)
    return pts, owner


def _cast_thickness(model: LoadedModel, idx: np.ndarray, dirs: np.ndarray) -> np.ndarray:
    """Distance from each face in `idx` along its unit direction in `dirs` to the far wall, as the median over
    several sample points per face (one, the centroid, without embree). A ray that leaves through a surface
    more than 60° off facing back (a slot wall, a corner, a wedge) has crossed no wall and counts as infinite;
    nan means nothing was hit at all (an open mesh). Returns an array over ALL faces."""
    mesh = model.mesh
    t = np.full(len(mesh.faces), np.nan)
    if len(idx) == 0:
        return t
    if has_embree():
        pts, owner = _sample_points(mesh, idx)
    else:
        pts, owner = mesh.triangles_center[idx], np.arange(len(idx))
    n_samples = len(pts) // len(idx)
    n = mesh.face_normals[idx[owner]]
    d_ray = dirs[owner]
    origins = pts - n * 1e-3                      # just inside the material; every ray direction points deeper
    try:
        loc, iray, itri = mesh.ray.intersects_location(origins, d_ray, multiple_hits=False)
    except Exception:
        return t
    if not len(iray):
        return t
    facing = np.einsum("ij,ij->i", mesh.face_normals[itri], d_ray[iray]) >= FACING_BACK
    d = np.linalg.norm(loc - origins[iray], axis=1)
    d[~facing] = np.inf
    samples = np.full((len(idx), n_samples), np.nan)
    samples[owner[iray], iray // len(idx)] = d
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)    # all-NaN rows are faces with no wall behind them
        med = np.nanmedian(samples, axis=1)
    t[idx] = med
    return t


def thickness_in_plane(model: LoadedModel) -> np.ndarray:
    """Per face: wall thickness measured in the layer plane, straight into the part along the horizontal
    part of the inward normal. That is what the perimeters see. nan for faces that are (nearly) horizontal."""
    def f():
        mesh = model.mesh
        idx = _ray_sample(model)
        h = -mesh.face_normals[idx][:, :2]
        hn = np.linalg.norm(h, axis=1)
        keep = hn >= IN_PLANE_MIN_H
        dirs = np.zeros((keep.sum(), 3))
        dirs[:, :2] = h[keep] / hn[keep][:, None]
        return _cast_thickness(model, idx[keep], dirs)
    return cached(model, "thickness_in_plane", f)


def thickness_vertical(model: LoadedModel) -> np.ndarray:
    """Per face: floor or roof thickness measured straight up or down through the part, in layers' terms.
    Only for faces within 45° of horizontal; nan elsewhere."""
    def f():
        mesh = model.mesh
        idx = _ray_sample(model)
        nz = mesh.face_normals[idx][:, 2]
        keep = np.abs(nz) > LAYER_FACE_NZ
        # The bottom-edge chamfer or fillet (elephant's-foot fix) is a sloped downward face a fraction of a
        # millimetre above the plate; straight up from it is the outer surface, not a floor. Flat faces on
        # the plate are still floors and still measured.
        vz_max = mesh.vertices[mesh.faces[idx]][:, :, 2].max(axis=1)
        foot = (nz < 0) & (nz > -0.95) & (vz_max <= ELEPHANT_FOOT_MM)
        keep &= ~foot
        dirs = np.zeros((keep.sum(), 3))
        dirs[:, 2] = -np.sign(nz[keep])
        return _cast_thickness(model, idx[keep], dirs)
    return cached(model, "thickness_vertical", f)


def thickness(model: LoadedModel) -> np.ndarray:
    """Per face: the smaller of the in-plane and the vertical thickness (nan where neither applies)."""
    def f():
        with np.errstate(invalid="ignore"):
            return np.fmin(thickness_in_plane(model), thickness_vertical(model))
    return cached(model, "thickness", f)


def support_landing(model: LoadedModel, tris: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For each triangle: height of the drop straight down to whatever is below, and whether that is the model.

    Returns (drop_mm, lands_on_model). A drop that hits nothing lands on the plate at Z = 0.
    """
    mesh = model.mesh
    cen = mesh.triangles_center[tris]
    origins = cen + np.array([0.0, 0.0, -1e-3])
    dirs = np.tile(np.array([0.0, 0.0, -1.0]), (len(tris), 1))
    drop = np.maximum(cen[:, 2], 0.0)
    on_model = np.zeros(len(tris), dtype=bool)
    try:
        loc, iray, _ = mesh.ray.intersects_location(origins, dirs, multiple_hits=False)
    except Exception:
        return drop, on_model
    if len(iray):
        d = origins[iray, 2] - loc[:, 2]
        hit = d > 0.05
        drop[iray[hit]] = d[hit]
        on_model[iray[hit]] = True
    return drop, on_model


# ---------------------------------------------------------- orientations ----
def candidate_orientations(model: LoadedModel) -> list[tuple[str, np.ndarray]]:
    """(label, 4x4 rotation) pairs: lay each large convex-hull face down, plus the six axis directions."""
    def f():
        mesh = model.mesh
        dirs: list[tuple[str, np.ndarray]] = []
        try:
            hull = mesh.convex_hull
            key = np.round(hull.face_normals, 2)
            uniq, inv = np.unique(key, axis=0, return_inverse=True)
            areas = np.bincount(inv.ravel(), weights=hull.area_faces)
            order = np.argsort(-areas)[:12]
            for i in order:
                n = hull.face_normals[np.flatnonzero(inv.ravel() == i)[0]]
                n = n / np.linalg.norm(n)
                k = int(np.argmax(np.abs(n)))
                tilt = math.degrees(math.acos(min(abs(float(n[k])), 1.0)))
                facing = ("+" if n[k] > 0 else "-") + "XYZ"[k]
                if tilt > 2:
                    # say which way it leans, so two faces that lean off the same axis in different
                    # directions get different names (a ring's chamfers gave two "-Y (33° off)" lines)
                    rest = np.abs(n).copy()
                    rest[k] = -1.0
                    j = int(np.argmax(rest))
                    lean = ("+" if n[j] > 0 else "-") + "XYZ"[j]
                    facing += f" ({tilt:.0f}° off, leaning {lean})"
                dirs.append((f"Lay the {facing} face down ({areas[i]:.0f} mm²)", n))
        except Exception:
            pass
        for label, v in (("As loaded", (0, 0, -1)), ("Flip upside down", (0, 0, 1)),
                         ("Tip onto the -X side", (-1, 0, 0)), ("Tip onto the +X side", (1, 0, 0)),
                         ("Tip onto the -Y side", (0, -1, 0)), ("Tip onto the +Y side", (0, 1, 0))):
            dirs.append((label, np.array(v, dtype=float)))
        out: list[tuple[str, np.ndarray]] = []
        seen: list[np.ndarray] = []
        down = np.array([0.0, 0.0, -1.0])
        for label, d in dirs:
            if any(float(d @ s) > math.cos(math.radians(3)) for s in seen):
                continue
            seen.append(d)
            if float(d @ down) > 0.99999:
                R = np.eye(4)
            elif float(d @ down) < -0.99999:
                R = trimesh.transformations.rotation_matrix(math.pi, [1, 0, 0])
            else:
                R = trimesh.geometry.align_vectors(d, down)
            out.append((label, np.asarray(R, dtype=float)))
        return out
    return cached(model, "orientations", f)
