"""Fillet fixes: the options for check 03 (a concave fillet under an overhang).

All three start the same way: the fillet's faces are removed with the kernel's defeaturing, which extends the two
faces either side until they meet again along a sharp edge. Then:
  chamfer   a 45° chamfer on that edge, the same size as the fillet was: the course tip "fillet in XY, chamfer in Z"
  fillet    a new, smaller fillet on that edge (the check will still flag it: it is still a fillet under an overhang)
  remove    leave the sharp edge
Data from the rule: faces (B-rep face indices of the fillet), radius, center (centroid), axis (None for a torus).

Finding the recovered edge: the fillet's neighbours are the faces that share its two LONG boundary edges (ranked by
shared edge length; the short ones are the end caps). After defeaturing, the edges common to those two neighbours'
images in the new solid are the recovered edge(s). Defeaturing can refuse where a fillet blends into others at the
corners; that comes back as an error and the card greys the option out.

Before a chamfer or a new fillet goes on the recovered edge, the two faces either side are checked over the band
it would cover (clearance.py, Paul 08/12/2026): a hole, a slot or a pocket opening within `size` of the edge means
the option is refused and the corner is left for support. Planar neighbours only; a curved one is left to the
kernel.
"""
from __future__ import annotations

import numpy as np

from layerwise.fix.base import FixOption, FixParam, Target
from layerwise.model import LoadedModel
from layerwise.rules.base import PrinterProfile


def _o():
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
    from OCP.GCPnts import GCPnts_AbscissaPoint
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopExp import TopExp, TopExp_Explorer
    from OCP.TopoDS import TopoDS
    # The shape containers moved between kernel builds: 7.x names them in TopTools, 8.0 in OCP.collections
    try:
        from OCP.collections import IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as AncestorMap
        ListIterator = None
    except ImportError:  # pragma: no cover (older cadquery-ocp)
        from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape as AncestorMap
        from OCP.TopTools import TopTools_ListIteratorOfListOfShape as ListIterator
    return locals()


def _static(cls, name: str):
    return getattr(cls, name + "_s", None) or getattr(cls, name)


def _items(o, lst) -> list:
    """The shapes in a kernel list, whichever build's list it is."""
    if o["ListIterator"] is None:
        try:
            return list(lst)
        except TypeError:
            pass
    out = []
    it = o["ListIterator"](lst) if o["ListIterator"] is not None else None
    if it is None:
        n = lst.Size() if hasattr(lst, "Size") else lst.Extent()
        cur = lst.First() if n else None
        return [cur] if cur is not None and n == 1 else out
    while it.More():
        out.append(it.Value())
        it.Next()
    return out


def _edges(o, shape) -> list:
    out = []
    ex = o["TopExp_Explorer"](shape, o["TopAbs_EDGE"])
    while ex.More():
        out.append(_static(o["TopoDS"], "Edge")(ex.Current()))
        ex.Next()
    return out


def _count_faces(o, shape) -> int:
    n = 0
    ex = o["TopExp_Explorer"](shape, o["TopAbs_FACE"])
    while ex.More():
        n += 1
        ex.Next()
    return n


def _edge_length(o, edge) -> float:
    return float(_static(o["GCPnts_AbscissaPoint"], "Length")(o["BRepAdaptor_Curve"](edge)))


class _Removal:
    """The fillet faces removed from the solid, with the recovered edge(s) between its two neighbours."""

    def __init__(self, model: LoadedModel, target: Target) -> None:
        o = _o()
        shape = model.shape
        fillet_faces = [model.brep_face(i) for i in target.data["faces"]]
        if not fillet_faces or any(f is None for f in fillet_faces):
            raise ValueError("the fillet's faces could not be found on the solid")

        # Neighbours across the fillet's boundary edges, ranked by how much edge they share with it
        amap = o["AncestorMap"]()
        _static(o["TopExp"], "MapShapesAndAncestors")(shape, o["TopAbs_EDGE"], o["TopAbs_FACE"], amap)
        shared: dict[int, tuple[float, object]] = {}          # face hash -> (length, face)
        for ff in fillet_faces:
            for e in _edges(o, ff):
                idx = amap.FindIndex(e)
                if idx == 0:
                    continue
                for nb in _items(o, amap.FindFromIndex(idx)):
                    if any(nb.IsSame(x) for x in fillet_faces):
                        continue
                    h = nb.HashCode(1 << 30) if hasattr(nb, "HashCode") else id(nb)
                    length, _ = shared.get(h, (0.0, nb))
                    shared[h] = (length + _edge_length(o, e), nb)
        ranked = sorted(shared.values(), key=lambda t: -t[0])
        if len(ranked) < 2:
            raise ValueError("the fillet does not sit between two faces")
        self.neighbours = [ranked[0][1], ranked[1][1]]

        op = o["BRepAlgoAPI_Defeaturing"]()
        op.SetShape(shape)
        for ff in fillet_faces:
            op.AddFaceToRemove(ff)
        op.SetRunParallel(False)
        op.SetToFillHistory(True)
        op.Build()
        failed = not op.IsDone() or (hasattr(op, "HasErrors") and op.HasErrors())
        if failed:
            raise ValueError("the kernel could not remove this fillet (it blends into something it cannot rebuild)")
        self.shape = op.Shape()
        # OCP 8's defeaturing reports success and hands the solid back untouched when it cannot rebuild the
        # neighbours (Paul's cowl, 29/10/2026): count the faces to tell
        if _count_faces(o, self.shape) >= _count_faces(o, shape):
            raise ValueError("the kernel could not remove this fillet (it left the solid unchanged)")

        # Images of the two neighbours in the new solid, and the edges they now share
        images = []
        for nb in self.neighbours:
            mod = _items(o, op.Modified(nb))
            images.append(mod if mod else [nb])
        self.images = images
        edges_a = [e for f in images[0] for e in _edges(o, f)]
        edges_b = [e for f in images[1] for e in _edges(o, f)]
        self.edges = [ea for ea in edges_a if any(ea.IsSame(eb) for eb in edges_b)]
        if not self.edges:
            raise ValueError("the fillet was removed but no edge was recovered between its neighbours")
        self._o = o


def build_remove(model: LoadedModel, target: Target, params: dict) -> object:
    return _Removal(model, target).shape


def check_edges_clear(model: LoadedModel, rem: _Removal, size: float, what: str) -> None:
    """The band `size` wide either side of each recovered edge, on the planar neighbours, must be plain
    (clearance.py). The band is sampled on the original model's mesh: under the fillet the pushed samples sit in
    the fillet's own material, beyond it in the wall or the underside, and over an opening in air."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN, TopAbs_ON
    from layerwise.fix import clearance
    o = rem._o
    solid = BRepClass3d_SolidClassifier(rem.shape)

    def inside_defeatured(q) -> bool:
        solid.Perform(gp_Pnt(float(q[0]), float(q[1]), float(q[2])), 1e-4)
        return solid.State() == TopAbs_IN

    for edge in rem.edges:
        length = _edge_length(o, edge)
        if length < 2.0 * clearance.INSET + 0.2:
            continue
        crv = BRepAdaptor_Curve(edge)
        n_along = max(3, int(length / clearance.STEP) + 1)
        us = np.linspace(crv.FirstParameter(), crv.LastParameter(), n_along + 2)[1:-1]
        P = np.array([[crv.Value(u).X(), crv.Value(u).Y(), crv.Value(u).Z()] for u in us])
        e = P[-1] - P[0]
        if np.linalg.norm(e) < 1e-6:
            continue
        e /= np.linalg.norm(e)
        mid = P[len(P) // 2]
        rows = clearance.span(0.0, float(size), clearance.ROW)
        for faces in rem.images:
            for face in faces:
                face = _static(o["TopoDS"], "Face")(face)
                ad = BRepAdaptor_Surface(face)
                if ad.GetType() != GeomAbs_Plane:
                    continue
                ax = ad.Plane().Axis().Direction()
                n = np.array([ax.X(), ax.Y(), ax.Z()], dtype=float)       # the plane's normal, sign not yet known
                d = np.cross(n, e)
                if np.linalg.norm(d) < 1e-6:
                    continue
                d /= np.linalg.norm(d)
                clf = BRepClass_FaceClassifier()
                ok = False
                for sign in (1.0, -1.0):
                    q = mid + sign * d * 0.8
                    clf.Perform(face, gp_Pnt(float(q[0]), float(q[1]), float(q[2])), 1e-4)
                    if clf.State() in (TopAbs_IN, TopAbs_ON):
                        d = sign * d
                        ok = True
                        break
                if not ok:
                    continue
                # Which way is into the material? Asked of the DEFEATURED solid, whose corner is sharp: a point just
                # off the face is in the solid on one side and in air on the other. (The face's own orientation
                # flag is not to be trusted on a face handed back by the defeaturing, and on the original mesh both
                # sides sit in fillet material near the corner.)
                q = mid + d * 0.8
                if inside_defeatured(q + n * clearance.DEPTH):
                    inward = n
                elif inside_defeatured(q - n * clearance.DEPTH):
                    inward = -n
                else:
                    continue
                pts = (P[:, None, :] + d[None, None, :] * rows[None, :, None]).reshape(-1, 3)
                clearance.check(model, pts, inward, what)


def _healed(shape):
    """A chamfer or fillet round a full circle can come back with a topology slip the kernel's own ShapeFix
    mends (the R2 ring at a boss root, 29/10/2026); hand it the solid only when the check fails."""
    from OCP.BRepCheck import BRepCheck_Analyzer
    if BRepCheck_Analyzer(shape).IsValid():
        return shape
    from OCP.ShapeFix import ShapeFix_Shape
    fx = ShapeFix_Shape(shape)
    fx.Perform()
    return fx.Shape()


def _fused_ring_chamfer(model: LoadedModel, target: Target, size: float) -> object:
    """A chamfer for a concave ring fillet WITHOUT removing it: a triangle in the corner's profile, revolved about
    the ring's axis and fused in. A concave fillet is a cove of material in an inside corner; the chamfer's triangle
    (legs along the two walls, hypotenuse across) holds that cove entirely, so fusing it buries the fillet and
    leaves the straight chamfer face. The walls are read off the ring's neighbours: the flat face it is tangent to,
    and the cone or cylinder on its other side (a boss root, a countersunk lip). The corner vertex is pushed a
    little into the material so no face of the tool lies on a face of the solid. Where the second wall is not a
    cone or cylinder all the way round (a blend into a curved skin), the triangle follows the part it is, and the
    fill may sit inside the material or stand a hair proud elsewhere; check 10 will say if slivers result.
    Paul's cowl, 29/10/2026: the inner R1.0 ring the kernel's defeaturing would not touch."""
    import math
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Torus
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt
    o = _o()
    shape = model.shape
    ring = [model.brep_face(i) for i in target.data["faces"]]
    if not ring or any(f is None for f in ring):
        raise ValueError("the fillet's faces could not be found on the solid")
    ad = BRepAdaptor_Surface(ring[0])
    if ad.GetType() != GeomAbs_Torus:
        raise ValueError("only a ring fillet (a torus) can be chamfered by filling")
    tor = ad.Torus()
    pos = tor.Position()
    C = np.array([pos.Location().X(), pos.Location().Y(), pos.Location().Z()])
    A = np.array([pos.Direction().X(), pos.Direction().Y(), pos.Direction().Z()])
    R, r = float(tor.MajorRadius()), float(tor.MinorRadius())
    # Neighbours ranked by shared edge length
    amap = o["AncestorMap"]()
    _static(o["TopExp"], "MapShapesAndAncestors")(shape, o["TopAbs_EDGE"], o["TopAbs_FACE"], amap)
    shared: dict[int, tuple[float, object]] = {}
    for ff in ring:
        for e in _edges(o, ff):
            idx = amap.FindIndex(e)
            if idx == 0:
                continue
            for nb in _items(o, amap.FindFromIndex(idx)):
                if any(nb.IsSame(x) for x in ring):
                    continue
                h = nb.HashCode(1 << 30) if hasattr(nb, "HashCode") else id(nb)
                length, _ = shared.get(h, (0.0, nb))
                shared[h] = (length + _edge_length(o, e), nb)
    ranked = [_static(o["TopoDS"], "Face")(nb) for _, nb in sorted(shared.values(), key=lambda t: -t[0])]
    plane = wall = None
    for nb in ranked:
        kind = BRepAdaptor_Surface(nb).GetType()
        if plane is None and kind == GeomAbs_Plane:
            plane = nb
        elif wall is None and kind in (GeomAbs_Cone, GeomAbs_Cylinder):
            wall = nb
    if plane is None or wall is None:
        raise ValueError("the ring does not sit between a flat face and a cone or cylinder")
    # The profile plane: rho out from the axis, t along it, origin at the torus centre
    pl = BRepAdaptor_Surface(plane).Plane()
    P0 = np.array([pl.Location().X(), pl.Location().Y(), pl.Location().Z()])
    t_p = float((P0 - C) @ A)
    if abs(abs(t_p) - r) > 0.2:
        raise ValueError("the flat face is not tangent to the ring")
    wa = BRepAdaptor_Surface(wall)
    Pc = np.array([R, 0.0])                                   # the tube's centre circle
    if wa.GetType() == GeomAbs_Cone:
        cn = wa.Cone()
        apex = np.array([cn.Apex().X(), cn.Apex().Y(), cn.Apex().Z()])
        t_apex = float((apex - C) @ A)
        tan_a = math.tan(abs(float(cn.SemiAngle())))
        d = np.array([tan_a * (1.0 if t_p > t_apex else -1.0), 1.0])
        d /= np.linalg.norm(d)
        Q0 = np.array([0.0, t_apex])
    else:
        cy = wa.Cylinder()
        d = np.array([0.0, 1.0])
        Q0 = np.array([float(cy.Radius()), 0.0])
    # Corner: the wall line at t = t_p; tangent points: on the plane straight off the tube centre, on the wall the
    # foot of the perpendicular from the tube centre
    s = (t_p - Q0[1]) / d[1]
    Cc = Q0 + s * d
    Ap = np.array([R, t_p])
    Bp = Q0 + float((Pc - Q0) @ d) * d
    if abs(float(np.linalg.norm(Pc - Bp)) - r) > 0.2:
        raise ValueError("the second wall is not tangent to the ring")
    la, lb = Ap - Cc, Bp - Cc
    L = max(float(np.linalg.norm(la)), float(np.linalg.norm(lb)))
    legs = max(float(size), 1.15 * L)                        # at least enough to hold the cove, else the chamfer asked for
    ua, ub = la / max(np.linalg.norm(la), 1e-9), lb / max(np.linalg.norm(lb), 1e-9)
    # A lip round a hole: the flat face ends at the bore, and the chamfer may run right out to it but not into it
    from layerwise.rules.geometry import cylinders
    for cyl in cylinders(model):
        if not cyl.is_hole or abs(float(cyl.axis @ A)) < 0.99:
            continue
        off = cyl.center - C
        if float(np.linalg.norm(off - float(off @ A) * A)) > 1.0 or cyl.radius >= Cc[0]:
            continue
        legs = min(legs, (Cc[0] - cyl.radius - 0.05) / max(abs(float(ua[0])), 1e-9))
    helper = np.array([1.0, 0.0, 0.0]) if abs(A[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    U = helper - float(helper @ A) * A
    U /= np.linalg.norm(U)
    h = (ub - ua)
    h /= max(np.linalg.norm(h), 1e-9)                         # the chamfer's direction, flat face to wall
    W = np.array([ub[1], -ub[0]])                             # across the wall
    if float(W @ ua) > 0:
        W = -W                                                 # into the wall, away from the open corner

    def wall_hit(legs_try: float):
        """Where a chamfer of these legs really meets the wall: its line cast against the mesh. The wall need not
        stay the cone or cylinder the ring is tangent to (the cowl's lip flares out on blends just below its cone
        band, and the hollow under its cap opens to the outside), so a chamfer drawn to the cone's line can end in
        mid-air with the tool's edges exposed."""
        a = Cc + ua * legs_try
        o3 = C + (a[0] + 0.05 * h[0]) * U + (a[1] + 0.05 * h[1]) * A
        d3 = h[0] * U + h[1] * A
        try:
            locs, _, tri = model.mesh.ray.intersects_location(o3[None, :], d3[None, :], multiple_hits=False)
        except Exception:
            return None
        if not len(locs):
            return None
        dist = float(np.linalg.norm(locs[0] - o3)) + 0.05
        if not 0.2 < dist < 4.0 * legs_try:
            return None
        n = model.mesh.face_normals[int(tri[0])]
        return a, a + h * dist, np.array([-float(n @ U), -float(n @ A)])

    hit = wall_hit(legs)
    if hit is None:
        # Shrink until the line meets the wall, then tell the user the biggest size that fits here
        lo, fit = 1.15 * L, None
        probe = legs
        for _ in range(12):
            probe *= 0.85
            if probe < lo:
                break
            fit = wall_hit(probe)
            if fit is not None:
                break
        biggest = probe if fit is not None else lo
        raise ValueError(f"a {size:.1f} mm chamfer cannot reach the wall here (the corner opens out beyond it); "
                         f"up to about {biggest:.1f} mm fits")
    Ae, Be, Wm = hit
    if np.linalg.norm(Wm) > 0.3:
        W = Wm / np.linalg.norm(Wm)
    # The tool hugs the corner from inside the material: the hypotenuse carries 0.3 mm past the wall, the rest of
    # the loop runs inside the wall, up through the corner and back inside the flat face, so the only new surface
    # is the chamfer itself, each end a clean crossing (a leg ending ON a wall left a sliver; a third vertex near
    # the corner let a long chamfer's return edge cross the hollow under a cap)
    Be_ext = Be + h * 0.3
    N = -(ub - float(ub @ ua) * ua)
    N /= max(np.linalg.norm(N), 1e-9)                         # into the flat face's material
    Wc = np.array([ub[1], -ub[0]])
    if float(Wc @ ua) > 0:
        Wc = -Wc
    P1 = Be_ext + W * 0.5
    P2 = Cc + Wc * 0.6 + N * 0.4
    P3 = Ae + N * 0.4

    def p3(q):
        p = C + float(q[0]) * U + float(q[1]) * A
        return gp_Pnt(float(p[0]), float(p[1]), float(p[2]))

    w = BRepBuilderAPI_MakeWire()
    loop = [Ae, Be_ext, P1, P2, P3]
    for a, b in zip(loop, loop[1:] + loop[:1]):
        w.Add(BRepBuilderAPI_MakeEdge(p3(a), p3(b)).Edge())
    face = BRepBuilderAPI_MakeFace(w.Wire(), True).Face()
    tool = BRepPrimAPI_MakeRevol(face, gp_Ax1(p3((0.0, 0.0)), gp_Dir(float(A[0]), float(A[1]), float(A[2]))), 2.0 * math.pi).Shape()
    op = BRepAlgoAPI_Fuse(shape, tool)
    if not op.IsDone():
        raise ValueError("boolean fuse failed")
    return _healed(op.Shape())


def build_chamfer(model: LoadedModel, target: Target, params: dict) -> object:
    try:
        rem = _Removal(model, target)
    except ValueError as exc:
        if "unchanged" in str(exc) and target.data.get("axis") is None:
            return _fused_ring_chamfer(model, target, float(params["size"]))    # a ring the kernel will not remove
        raise
    o = rem._o
    check_edges_clear(model, rem, float(params["size"]), "A chamfer")
    mk = o["BRepFilletAPI_MakeChamfer"](rem.shape)
    for e in rem.edges:
        mk.Add(float(params["size"]), e)
    mk.Build()
    if not mk.IsDone():
        raise ValueError("the kernel could not chamfer the recovered edge at that size")
    return _healed(mk.Shape())


def build_fillet(model: LoadedModel, target: Target, params: dict) -> object:
    rem = _Removal(model, target)
    o = rem._o
    check_edges_clear(model, rem, float(params["radius"]), "A fillet")
    mk = o["BRepFilletAPI_MakeFillet"](rem.shape)
    for e in rem.edges:
        mk.Add(float(params["radius"]), e)
    mk.Build()
    if not mk.IsDone():
        raise ValueError("the kernel could not fillet the recovered edge at that radius")
    return _healed(mk.Shape())


def fillet_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    r = float(target.data["radius"])
    size = round(max(min(r, 20.0), 0.5), 1)
    # (target.data may carry "cap", the flat face's width out to a hole on the ring's axis; the default stays the
    # fillet's own size because a wider chamfer under a hollow lip may have no wall to reach, see
    # _fused_ring_chamfer, which then names the size that fits)
    return [
        FixOption("chamfer", "Chamfer",
                  "Removes the fillet and puts a 45° chamfer on the edge instead, the same size the fillet was. A 45° "
                  "slope prints clean with no support.",
                  build_chamfer, params=[FixParam("size", "Size", size, 0.5, 50.0, 0.5, decimals=1)], recommended=True),
        FixOption("fillet", "Smaller fillet",
                  "Removes the fillet and puts a smaller one on the edge, for a softer look that needs less support.",
                  build_fillet, params=[FixParam("radius", "Radius", min(2.0, size), 0.5, 50.0, 0.5, decimals=1)],
                  note="The check will still flag it: a fillet under an overhang runs past the limit at any radius, and "
                       "what the old fillet covered becomes a flat underside that check 02 may call a cantilever. Pick "
                       "this for looks, not for printing."),
        FixOption("remove", "Remove",
                  "Removes the fillet and leaves the sharp corner.",
                  build_remove,
                  note="What was under the fillet becomes a flat underside: check 02 may call it a cantilever."),
    ]
