"""Custom support: a block of its own between a hanging face and the top that stands under it (check 02, kind
"cantilever", beside the wedge and the join).

Paul, 14/12/2026, looking at the join's card on the trim (the flat under one boss carried down onto its twin): "I
want to add another feature which is Custom Support ... instead of joining the parts together it puts a block in
between them. The offset from the top of the feature will always be the layer height and for the bottom as well.
For example the block here should have a gap at the top of 0.2 and 0.2 on the bottom." It is check 08's own
advice ("model it as a solid body with a 0.2 mm gap") done for the user: the face prints resting on the block, the
block on the feature below, and both joints are one layer of air, so the block breaks away and the part itself is
not changed at all.

So this option adds a body and never edits the part. That is why it is built off the mesh, with no boolean
against the part's solid: nothing a customer's file can do to the kernel can stop it, and the part comes out of
the fix byte for byte as it went in. What it builds:

  top       the face's own plane, one layer lower. The face is read as a plane through its mesh (a moulded tab's
            underside is a degree off level, and the block's top leans with it, so the gap is one layer all over).
  bottom    the plane of what stands under the face, one layer higher, read the same way from rays dropped from
            all over the face. What is under it must be one flat top: a step or a slope under part of the face
            would leave the block hanging off the higher part, so that is refused. With none of the part under
            any of the face the block stands on the build plate instead, with no gap under it (0.6.15, Paul,
            14/12/2026: "add the support from the build plate option too"); a block more than twenty times
            taller than it is wide is refused, since it would fall over before it held anything up.
  outline   the face's outline (windows and all, off its triangles), less everything else that comes within the
            side gap of the column between the two planes: the wall the face hangs from, a rib under it, the
            round of a boss. That is read level by level: the part's surface is cut every quarter millimetre
            through the column, each cut drawn in plan and fattened by the side gap, and the lot taken out of the
            outline. What is left can still be inside the part (the far side of a wall, the middle of a rib wider
            than twice the gap), so each piece is tested for that and dropped; pieces too narrow to print (two
            line widths) are dropped too.

The block is a straight prism of that outline, cut off by the two planes: plain faces, upright sides.

The checks have to know what it is, or the face would still read as a cantilever and the block's own underside as
an unsupported ceiling: an underside with a top a layer under it is "held" (rules/geometry.py held_undersides),
whether this option put the top there or the user modelled it in CAD.
"""
from __future__ import annotations

import numpy as np

from layerwise.fix.base import Target
from layerwise.fix.clearance import Blocked
from layerwise.fix.holes import _common, _o, _pnt
from layerwise.model import LoadedModel

LEVEL = 0.25          # mm between the levels the column is read at
FLAT = 0.1            # mm the top under the face may stray from one plane
MIN_LAYERS = 2        # the least a block may be tall, in layers (and never under 0.4 mm): two printed layers
SLENDER = 20.0        # the most a block may be taller than it is wide (a 2 mm block: 40 mm)
LEFT = "Left as it is: let the slicer support this one."


def _plane(pts: np.ndarray) -> tuple[np.ndarray, float]:
    """z = a x + b y + c through the points (least squares): ((a, b, c), the furthest any point is from it)."""
    A = np.column_stack([pts[:, 0], pts[:, 1], np.ones(len(pts))])
    coef, *_ = np.linalg.lstsq(A, pts[:, 2], rcond=None)
    return coef, float(np.abs(A @ coef - pts[:, 2]).max())


def _at(coef: np.ndarray, xy: np.ndarray) -> np.ndarray:
    return coef[0] * xy[:, 0] + coef[1] * xy[:, 1] + coef[2]


def _polygons(geom) -> list:
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom]
    return [g for g in getattr(geom, "geoms", []) for g in _polygons(g)]


def _cuts(P: np.ndarray, levels: np.ndarray) -> np.ndarray:
    """Where triangles P (k, 3, 3) cross each level, drawn in plan: segments (m, 2, 2)."""
    out = []
    Q = np.roll(P, -1, axis=1)
    for z0 in levels:
        d = P[:, :, 2] - z0
        d = np.where(d == 0.0, 1e-9, d)
        below = d < 0
        cross = below != np.roll(below, -1, axis=1)                # edge i runs from vertex i to i + 1
        rows = np.flatnonzero(cross.sum(axis=1) == 2)
        if len(rows) == 0:
            continue
        di, dj = d[rows], np.roll(d, -1, axis=1)[rows]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.where(cross[rows], di / (di - dj), 0.0)
        X = P[rows] + t[:, :, None] * (Q[rows] - P[rows])
        two = np.argsort(~cross[rows], axis=1, kind="stable")[:, :2]
        out.append(X[np.arange(len(rows))[:, None], two][:, :, :2])
    return np.vstack(out) if out else np.zeros((0, 2, 2))


def footprint(model: LoadedModel, tris: np.ndarray, layer: float, gap: float, line_width: float):
    """What the block is: (its pieces in plan as shapely polygons, the top plane, the bottom plane), the planes as
    (a, b, c) of z = a x + b y + c. `tris`: the triangles of the underside (one face of the solid, or any flat
    region of the mesh). Raises Blocked when no block can stand here."""
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union
    from layerwise.rules.geometry import _air_under, _grid_points
    mesh = model.mesh
    tris = np.asarray(tris, dtype=np.int64)
    P = mesh.vertices[mesh.faces[tris]]
    # the top follows the FLAT of the underside: a region can carry the first facets of a fillet round its edge,
    # which rise away from the flat and must not tip the plane
    nrm = mesh.face_normals[tris]
    w = mesh.area_faces[tris]
    mean = (nrm * w[:, None]).sum(axis=0)
    mean /= max(float(np.linalg.norm(mean)), 1e-12)
    flat = nrm @ mean > 0.9986                                       # within 3 degrees of the way most of it faces
    top, _ = _plane((P[flat] if flat.sum() >= 1 else P).reshape(-1, 3))
    if np.hypot(top[0], top[1]) > 0.2:                               # (a sliver of a face can fit any plane at all)
        top = np.array([0.0, 0.0, float(P[:, :, 2].min())])
    # what stands under the face, from all over it
    pts = _grid_points(P, 0.5, 4000)
    down = np.tile([0.0, 0.0, -1.0], (len(pts), 1))
    if not np.asarray(mesh.ray.intersects_any(pts - np.array([0.0, 0.0, 0.02]), down), dtype=bool).any():
        # none of the part under any of the face: the block stands on the build plate, with no gap under it
        bottom = np.array([0.0, 0.0, float(mesh.bounds[0][2])])
    else:
        air = _air_under(model, pts)
        if np.isinf(air).mean() > 0.03:
            raise Blocked("Part of this face has nothing under it for a support block to stand on, or stands over "
                          f"a slope. {LEFT}")
        ok = np.isfinite(air)
        land = np.column_stack([pts[ok, :2], pts[ok, 2] - air[ok]])
        bottom, stray = _plane(land)
        if stray > FLAT:
            raise Blocked("What lies under this face is not one flat top (a step, or two features at different "
                          f"heights), so a plain block cannot stand on it with an even gap. {LEFT}")
        bottom = bottom + np.array([0.0, 0.0, stray + layer])       # a layer clear of the highest of it
    top = top - np.array([0.0, 0.0, layer])
    corners = P.reshape(-1, 3)[:, :2]
    tall = _at(top, corners) - _at(bottom, corners)
    least = max(0.4, MIN_LAYERS * layer)
    if float(tall.min()) < least:
        raise Blocked(f"Only {float(tall.min()) + 2 * layer:.1f} mm lies between this face and what is under it: "
                      f"too little for a support block with a {layer:g} mm gap above and below. {LEFT}")
    outline = unary_union([Polygon(t[:, :2]) for t in P if Polygon(t[:, :2]).area > 1e-9]).buffer(0)
    # everything else of the part that comes into the column between the two planes, level by level
    z_lo, z_hi = float(_at(bottom, corners).min()), float(_at(top, corners).max())
    x0, y0, x1, y1 = outline.bounds
    reach = gap + 0.5
    V = mesh.vertices[mesh.faces]
    lo, hi = V.min(axis=1), V.max(axis=1)
    near = ((hi[:, 0] >= x0 - reach) & (lo[:, 0] <= x1 + reach) & (hi[:, 1] >= y0 - reach) & (lo[:, 1] <= y1 + reach)
            & (hi[:, 2] > z_lo) & (lo[:, 2] < z_hi))
    levels = np.unique(np.concatenate([np.arange(z_lo + 0.013, z_hi, LEVEL), [z_hi - 0.013]]))
    segs = _cuts(V[near], levels)
    free = outline
    if len(segs):
        # only the cuts that come within the side gap of the outline, each fattened by itself and the lot merged:
        # a freeform skin gives tens of thousands of short cuts here, and fattening them as one piece of linework
        # took minutes on the trim (a hundredth of a millimetre is as fine as a cut needs telling from the next)
        import shapely
        segs = np.unique(np.round(segs.reshape(-1, 4), 2), axis=0).reshape(-1, 2, 2)
        segs = segs[np.linalg.norm(segs[:, 0] - segs[:, 1], axis=1) > 1e-6]
        lines = shapely.linestrings(segs)
        shapely.prepare(outline)
        lines = lines[shapely.dwithin(outline, lines, gap)]
        if len(lines):
            free = outline.difference(shapely.union_all(shapely.buffer(lines, gap, quad_segs=3)))
    half = line_width                                               # a piece narrower than two lines cannot print
    pieces = []
    slim = 0.0
    for piece in _polygons(free):
        for part in _polygons(piece.buffer(-half, join_style=2).buffer(half, join_style=2)):
            if part.area < 1.0:
                continue
            # inside the part at any level (behind the wall, in the middle of a rib)? then it is not air
            bx0, by0, bx1, by1 = part.bounds
            gx, gy = np.meshgrid(np.arange(bx0 + 0.2, bx1, 0.6), np.arange(by0 + 0.2, by1, 0.6))
            rp = part.representative_point()
            xy = np.array([(rp.x, rp.y)] + [(x, y) for x, y in zip(gx.ravel(), gy.ravel())
                                            if part.contains(Point(x, y))][:150])
            zs = levels[::max(1, len(levels) // 12)]
            probe = np.array([(x, y, z) for x, y in xy for z in zs])
            if np.asarray(mesh.contains(probe), dtype=bool).any():
                continue
            # a block many times taller than it is wide falls over before it holds anything up
            lo_r, hi_r = half, 6.0                                  # the widest circle that fits in it, by halving
            for _ in range(8):
                mid = (lo_r + hi_r) / 2.0
                lo_r, hi_r = (mid, hi_r) if not part.buffer(-mid).is_empty else (lo_r, mid)
            thick = 2.0 * lo_r
            if float(tall.max()) > SLENDER * thick:
                slim = max(slim, float(tall.max()) / thick)
                continue
            pieces.append(part.simplify(0.005))
    if not pieces and slim:
        raise Blocked(f"A support block here would be {tall.max():.0f} mm tall and about {tall.max() / slim:.1f} mm "
                      f"wide: too tall and thin to stand while it prints. {LEFT}")
    if not pieces:
        raise Blocked(f"There is no room under this face for a support block that stands {gap:g} mm clear of the "
                      f"walls round it. {LEFT}")
    return pieces, top, bottom


def outline(before: LoadedModel, after: LoadedModel) -> np.ndarray:
    """The edges of the bodies the option added, as line segments (k, 2, 3), for the wizard to lay over the preview
    in amber: the block is the part's own colour and stands a layer clear of it, which the preview alone barely
    shows (as a bridge's corners are outlined, fix/bridges.py). The new bodies are the last in the model, so
    their faces are the ones numbered after the old model's."""
    if before.shape is None or after.face_ids is None:
        return np.zeros((0, 2, 3))
    before.brep_face(0)
    new = np.asarray(after.face_ids) >= len(before._brep_faces)
    mesh = after.mesh
    adj = mesh.face_adjacency
    rows = (new[adj[:, 0]] & new[adj[:, 1]] & (after.face_ids[adj[:, 0]] != after.face_ids[adj[:, 1]])
            & (mesh.face_adjacency_angles > np.radians(20.0)))
    return np.asarray(mesh.vertices[mesh.face_adjacency_edges[rows]], dtype=float)


def _wire(o, ring, z: float):
    wire = o["BRepBuilderAPI_MakeWire"]()
    pts = [(float(x), float(y)) for x, y in list(ring.coords)[:-1]]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        if abs(a[0] - b[0]) + abs(a[1] - b[1]) < 1e-7:
            continue
        wire.Add(o["BRepBuilderAPI_MakeEdge"](_pnt(o, (a[0], a[1], z)), _pnt(o, (b[0], b[1], z))).Edge())
    return wire.Wire()


def _half_space(o, coef: np.ndarray, at: tuple[float, float], above: bool):
    """Everything above (or below) the plane z = a x + b y + c, as a solid to intersect with."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeHalfSpace
    from OCP.gp import gp_Pln
    z = float(coef[0] * at[0] + coef[1] * at[1] + coef[2])
    n = np.array([-coef[0], -coef[1], 1.0])
    n /= np.linalg.norm(n)
    face = o["BRepBuilderAPI_MakeFace"](gp_Pln(_pnt(o, (at[0], at[1], z)), o["gp_Dir"](float(n[0]), float(n[1]), float(n[2])))).Face()
    side = 1.0 if above else -1.0
    return BRepPrimAPI_MakeHalfSpace(face, _pnt(o, (at[0], at[1], z + side))).Solid()


def build_support(model: LoadedModel, target: Target, params: dict, layer: float, line_width: float) -> object:
    """The support's bodies alone (a compound of solids): build_candidate puts them beside the part."""
    from shapely.geometry.polygon import orient
    from layerwise.model.step_loader import check_shape, compound_of, solids_of
    o = _o()
    from layerwise.rules.geometry import face_tables
    tris = target.data["tris"] if target.data.get("tris") is not None else face_tables(model).tris(int(target.data["face"]))
    pieces, top, bottom = footprint(model, tris, layer, float(params["gap"]), line_width)
    bodies = []
    for piece in pieces:
        piece = orient(piece)
        xy = np.asarray(piece.exterior.coords)
        z_lo, z_hi = float(_at(bottom, xy).min()) - 1.0, float(_at(top, xy).max()) + 1.0
        mk = o["BRepBuilderAPI_MakeFace"](_wire(o, piece.exterior, z_lo), True)
        for ring in piece.interiors:
            mk.Add(_wire(o, ring, z_lo))                           # a window through the face stays open
        prism = o["BRepPrimAPI_MakePrism"](mk.Face(), o["gp_Vec"](0.0, 0.0, z_hi - z_lo)).Shape()
        at = (float(xy[:, 0].mean()), float(xy[:, 1].mean()))
        block = _common(o, _common(o, prism, _half_space(o, top, at, above=False)), _half_space(o, bottom, at, above=True))
        valid, n = check_shape(block)
        if not valid or n != 1:
            raise ValueError("the kernel could not cut the support block to its two planes")
        bodies.extend(solids_of(block))
    return compound_of(bodies)
