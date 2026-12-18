"""Line views of a STEP part for the schematics sheet (phase 1 of the auto-dimension plan, 18/12/2026).

The kernel's hidden-line removal projects the solid along a view direction and hands its edges back in three
kinds: visible, hidden, and smooth (the seam between two tangent faces, such as the edge of a fillet). Each view
here is that projection in millimetres of the model, on paper axes of its own, plus the centre lines of the round
features: a cross on a hole, boss or slot seen face on, a line down the axis of one seen from the side.

Third angle. The FRONT is the part seen from in front; the TOP sits above it and the RIGHT view beside it, each
seen from its own side, so a feature keeps its place from one view to the next. FRONT is the view cube's FRONT
(the -Y side, where the printer's door is) unless another side hides a good deal less of the part. The sheet used
to take the Front button's view, which looks from behind (+Y): a hole on the left of the top view was on the
right of the front view, and the view labelled RIGHT was the left side.

Measured on the generated parts (17/12/2026): the exact algorithm takes 0.01 to 0.1 s a view, and 0.14 s on a
plate with 256 holes. The polygon algorithm is no faster and returns thousands of short segments, so it is not used.
Not yet timed on a freeform part of several hundred faces.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from layerwise.model import LoadedModel

Z = np.array([0.0, 0.0, 1.0])
CUBE_FRONT = (0.0, -1.0, 0.0)                      # the outward normal of the view cube's FRONT face (ui/viewcube.py)
SIDES = (CUBE_FRONT, (0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (-1.0, 0.0, 0.0))
CLEARLY_BETTER = 0.85                              # another side becomes the front only if it hides 15 % less line
FACE_ON = float(np.cos(np.radians(1.0)))           # |axis . eye| above this: the round feature is seen as a circle
SIDE_ON = float(np.sin(np.radians(1.0)))           # below this: it is seen from the side
ROUND_DEG = 300.0                                  # a cylinder covering less of the circle is a fillet, not a feature


@dataclass
class View:
    key: str                                       # top, front or right
    eye: np.ndarray                                # unit vector from the part to the eye
    xdir: np.ndarray                               # the model direction that runs to the right on paper
    ydir: np.ndarray                               # the model direction that runs up the paper
    box: tuple[float, float, float, float]         # the part's bounds on paper: (u0, u1, v0, v1), model mm
    visible: list[np.ndarray] = field(default_factory=list)   # polylines, (n, 2) each
    smooth: list[np.ndarray] = field(default_factory=list)
    hidden: list[np.ndarray] = field(default_factory=list)
    marks: list[tuple[float, float, float, float]] = field(default_factory=list)   # centre crosses: (u, v, half w, half h)
    axes: list[np.ndarray] = field(default_factory=list)                           # centre lines: (2, 2) each

    @property
    def width(self) -> float:
        return self.box[1] - self.box[0]

    @property
    def height(self) -> float:
        return self.box[3] - self.box[2]

    def on_paper(self, points: np.ndarray) -> np.ndarray:
        """Model points (n, 3) as paper (u, v)."""
        p = np.atleast_2d(np.asarray(points, dtype=float))
        return np.column_stack([p @ self.xdir, p @ self.ydir])


@dataclass
class Drawing:
    front: np.ndarray                              # the side the FRONT view is seen from
    views: dict[str, View]


def exact_bounds(model: LoadedModel) -> tuple[np.ndarray, np.ndarray]:
    """The solid's own bounding box, (lo, hi). The mesh of a round part stops a few hundredths short of the true
    edge (a Ø108 flange measured 107.97 across its facets), and a drawing must say 108. A mesh's is its own."""
    if "exact_bounds" not in model.cache:
        lo, hi = (np.asarray(b, dtype=float) for b in model.bounds)
        if model.kind == "brep" and model.shape is not None:
            try:
                from OCP.Bnd import Bnd_Box
                from OCP.BRepBndLib import BRepBndLib

                from layerwise.model.step_loader import _static
                box = Bnd_Box()
                _static(BRepBndLib, "AddOptimal")(model.shape, box, False, False)
                a, b = box.CornerMin(), box.CornerMax()
                elo, ehi = np.array([a.X(), a.Y(), a.Z()]), np.array([b.X(), b.Y(), b.Z()])
                if np.all(np.abs(elo - lo) < 0.5) and np.all(np.abs(ehi - hi) < 0.5):      # the same box, only truer
                    lo, hi = elo, ehi
            except Exception:                          # the kernel would not say: the mesh's box will do
                pass
        model.cache["exact_bounds"] = (np.round(lo, 4) + 0.0, np.round(hi, 4) + 0.0)
    return model.cache["exact_bounds"]


def frames(front=CUBE_FRONT) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """The three views of a third-angle sheet round one front: view key -> (eye, paper X)."""
    f = np.asarray(front, dtype=float)
    f = f / np.linalg.norm(f)
    r = np.cross(Z, f)                             # the front viewer's right-hand side
    return {"top": (Z.copy(), r), "front": (f, r), "right": (r, np.cross(Z, r))}


def iso_eye(front=CUBE_FRONT) -> np.ndarray:
    """Where the isometric is seen from: the corner that shows the front, the right side and the top."""
    f = np.asarray(front, dtype=float)
    f = f / np.linalg.norm(f)
    return (f + np.cross(Z, f) + Z) / np.sqrt(3.0)


def length(lines: list[np.ndarray]) -> float:
    return float(sum(np.linalg.norm(np.diff(p, axis=0), axis=1).sum() for p in lines))


def merged(lines: list[np.ndarray]) -> list[np.ndarray]:
    """Two-point lines lying on one straight line joined into single runs (anything longer passes through).
    Several faces often put a hidden edge in the same place, and dashes drawn twice out of step read as solid."""
    out: list[np.ndarray] = []
    runs: dict[tuple, tuple] = {}
    for p in lines:
        if len(p) != 2:
            out.append(p)
            continue
        a, b = p[0], p[1]
        t = b - a
        ln = float(np.linalg.norm(t))
        if ln < 1e-6:
            continue
        t = t / ln
        if t[0] < -1e-9 or (abs(t[0]) < 1e-9 and t[1] < 0):
            t = -t
        n = np.array([-t[1], t[0]])
        key = (round(float(t[0]), 3), round(float(t[1]), 3), round(float(a @ n), 2))
        runs.setdefault(key, (t, n, float(a @ n), []))[3].append(sorted((float(a @ t), float(b @ t))))
    for t, n, off, spans in runs.values():
        spans.sort()
        cur = list(spans[0])
        for s0, s1 in spans[1:]:
            if s0 <= cur[1] + 0.01:
                cur[1] = max(cur[1], s1)
            else:
                out.append(np.array([t * cur[0] + n * off, t * cur[1] + n * off]))
                cur = [s0, s1]
        out.append(np.array([t * cur[0] + n * off, t * cur[1] + n * off]))
    return out


def uncovered(hidden: list[np.ndarray], visible: list[np.ndarray], tol: float) -> list[np.ndarray]:
    """The hidden lines less whatever lies straight behind a visible one. The kernel hands the far edge of a
    plain block back as hidden although it sits exactly under the near edge: drawn, it is only ink under ink, but
    counted, it made every side look as if it hid something."""
    if not hidden or not visible:
        return hidden
    import shapely
    seen = [shapely.LineString(p) for p in visible]
    tree = shapely.STRtree(seen)
    out: list[np.ndarray] = []
    for p in hidden:
        line = shapely.LineString(p)
        near = tree.query(line, predicate="dwithin", distance=tol)
        if len(near):
            line = line.difference(shapely.union_all([seen[i] for i in near]).buffer(tol))
        for part in getattr(line, "geoms", [line]):
            if part.length > 5.0 * tol:
                out.append(np.asarray(part.coords, dtype=float)[:, :2])
    return out


def _edges(compound, deflection: float) -> list[np.ndarray]:
    """The edges of one of the projection's compounds as polylines on paper."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepLib import BRepLib
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection
    from OCP.GeomAbs import GeomAbs_Line
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    from layerwise.model.step_loader import _static
    out: list[np.ndarray] = []
    if compound is None or compound.IsNull():
        return out
    _static(BRepLib, "BuildCurves3d")(compound)    # the projection has 2D curves only until this is asked for
    to_edge = _static(TopoDS, "Edge")
    exp = TopExp_Explorer(compound, TopAbs_EDGE)
    while exp.More():
        edge = to_edge(exp.Current())
        exp.Next()
        try:
            curve = BRepAdaptor_Curve(edge)
        except Exception:                          # an edge the projection left without a curve
            continue
        if curve.GetType() == GeomAbs_Line:
            a, b = curve.Value(curve.FirstParameter()), curve.Value(curve.LastParameter())
            pts = [(a.X(), a.Y()), (b.X(), b.Y())]
        else:
            d = GCPnts_QuasiUniformDeflection(curve, deflection)
            if not d.IsDone():
                continue
            pts = [(d.Value(i).X(), d.Value(i).Y()) for i in range(1, d.NbPoints() + 1)]
        if len(pts) >= 2:
            out.append(np.asarray(pts, dtype=float))
    return out


def project(shape, eye, xdir, deflection: float = 0.02) -> tuple[list[np.ndarray], list[np.ndarray], list[np.ndarray]]:
    """The solid seen from `eye` with `xdir` running to the right: (visible, smooth, hidden) polylines, where
    paper Y is eye x xdir."""
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
    algo = HLRBRep_Algo()
    algo.Add(shape)
    algo.Projector(HLRAlgo_Projector(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(*(float(v) for v in eye)),
                                            gp_Dir(*(float(v) for v in xdir)))))
    algo.Update()
    algo.Hide()
    hs = HLRBRep_HLRToShape(algo)
    visible = _edges(hs.VCompound(), deflection) + _edges(hs.OutLineVCompound(), deflection)
    smooth = _edges(hs.Rg1LineVCompound(), deflection)
    hidden = merged(_edges(hs.HCompound(), deflection) + _edges(hs.OutLineHCompound(), deflection))
    return visible, smooth, uncovered(hidden, visible, max(0.03, 3.0 * deflection))


def _centre_lines(model: LoadedModel, view: View) -> None:
    """The centre cross of every hole, boss and slot seen face on, and the axis of every one seen from the side."""
    from layerwise.rules import geometry
    marks: dict[tuple[float, float], tuple[float, float]] = {}
    axes: list[np.ndarray] = []
    for c in geometry.cylinders(model):
        if c.coverage_deg < ROUND_DEG:
            continue
        along = abs(float(np.dot(c.axis, view.eye)))
        if along > FACE_ON:
            u, v = (round(float(x), 2) for x in view.on_paper(c.center)[0])
            old = marks.get((u, v), (0.0, 0.0))
            marks[(u, v)] = (max(old[0], float(c.radius)), max(old[1], float(c.radius)))
        elif along < SIDE_ON:
            half = c.axis * (c.length / 2.0)
            axes.append(view.on_paper(np.array([c.center - half, c.center + half])))
    for s in geometry.slots(model):
        if abs(float(np.dot(s.axis, view.eye))) <= FACE_ON:
            continue
        long_half = s.spacing / 2.0 + s.radius
        if abs(float(np.dot(s.across, view.xdir))) > FACE_ON:
            half = (long_half, float(s.radius))
        elif abs(float(np.dot(s.across, view.ydir))) > FACE_ON:
            half = (float(s.radius), long_half)
        else:
            continue                               # a slot lying at an angle in this view: no cross yet
        u, v = (round(float(x), 2) for x in view.on_paper(s.center)[0])
        marks[(u, v)] = half
    view.marks = [(u, v, hw, hh) for (u, v), (hw, hh) in sorted(marks.items())]
    view.axes = merged(axes)


def make(model: LoadedModel) -> Drawing | None:
    """The three line views of a STEP model as it sits, or None for a mesh (no solid to project)."""
    if model.kind != "brep" or model.shape is None:
        return None
    lo, hi = exact_bounds(model)
    deflection = max(0.01, float(np.linalg.norm(hi - lo)) / 20000.0)
    sides: dict[tuple, tuple] = {}

    def side(eye) -> tuple:
        key = tuple(round(float(v), 6) for v in eye)
        if key not in sides:
            sides[key] = project(model.shape, eye, np.cross(Z, eye), deflection)
        return sides[key]

    def hides(front) -> float:
        f = np.asarray(front, dtype=float)
        return length(side(f)[2]) + length(side(np.cross(Z, f))[2])

    front, best = np.asarray(CUBE_FRONT), hides(CUBE_FRONT)
    limit = best * CLEARLY_BETTER
    for cand in SIDES[1:]:
        h = hides(cand)
        if h < limit - 1e-6 and h < best:
            front, best = np.asarray(cand, dtype=float), h

    corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    views: dict[str, View] = {}
    for key, (eye, xdir) in frames(front).items():
        ydir = np.cross(eye, xdir)
        u, v = corners @ xdir, corners @ ydir
        view = View(key, eye, xdir, ydir, (float(u.min()), float(u.max()), float(v.min()), float(v.max())))
        view.visible, view.smooth, view.hidden = side(eye) if key != "top" else project(model.shape, eye, xdir, deflection)
        _centre_lines(model, view)
        views[key] = view
    return Drawing(front, views)
