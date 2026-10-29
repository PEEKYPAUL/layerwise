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
        edges_a = [e for f in images[0] for e in _edges(o, f)]
        edges_b = [e for f in images[1] for e in _edges(o, f)]
        self.edges = [ea for ea in edges_a if any(ea.IsSame(eb) for eb in edges_b)]
        if not self.edges:
            raise ValueError("the fillet was removed but no edge was recovered between its neighbours")
        self._o = o


def build_remove(model: LoadedModel, target: Target, params: dict) -> object:
    return _Removal(model, target).shape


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


def build_chamfer(model: LoadedModel, target: Target, params: dict) -> object:
    rem = _Removal(model, target)
    o = rem._o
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
