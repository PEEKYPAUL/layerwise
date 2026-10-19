"""Orca-style gizmos drawn inside the pyvista viewport.

RotateGizmo: three rings (X red, Y green, Z blue) around the part. Drag a ring to turn the part about
that axis; tick marks every 5 degrees appear on the ring you hover. The angle snaps to 5 degree steps
while the cursor is on the ring band and to 45 degree steps while it is inside the inner band, exactly
as OrcaSlicer's GLGizmoRotate does. The rotation is applied live to the actor and handed back on
release, so the part is re-seated on the plate and the checks re-run once.

LayOnFaceGizmo: the flat faces of the part's convex hull are drawn as translucent patches; hover one
and click it to put that face on the plate (OrcaSlicer's "Place on face").

Both take the mouse through observers on the VTK interactor registered with a higher priority than
the camera style, and abort the event when they consume it so the camera does not move as well.
"""
from __future__ import annotations

import math

import numpy as np
import pyvista as pv
import trimesh
from vtkmodules.vtkRenderingCore import vtkCellPicker

from layerwise import brand

AXIS_COLOUR = {0: (0.80, 0.12, 0.12), 1: (0.10, 0.65, 0.10), 2: (0.15, 0.32, 0.90)}
AXIS_HOVER = {0: (1.00, 0.40, 0.40), 1: (0.40, 1.00, 0.40), 2: (0.45, 0.60, 1.00)}
GREY = (0.6, 0.6, 0.6)

# OrcaSlicer GLGizmoRotate constants
OFFSET_MM = 5.0               # ring radius = bounding-sphere radius + this
SCALE_STEPS = 72              # one tick every 5 degrees
SCALE_LONG_EVERY = 2
SCALE_LONG_TOOTH = 0.10       # of the radius
SNAP_REGIONS = 8              # 45 degree coarse snaps
GRABBER_OFFSET = 0.15         # of the radius
ANGLE_RESOLUTION = 64

# Lay on face
FACE_MIN_AREA_FRACTION = 0.002
FACE_MAX = 40
FACE_SHRINK = 0.9
FACE_LIFT_MM = 0.1


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def _axes_basis(i: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(axis, e1, e2) with e1 x e2 = axis: angles in the ring plane run from e1 towards e2."""
    e = np.eye(3)
    return e[i], e[(i + 1) % 3], e[(i + 2) % 3]


def _about(R: np.ndarray, centre: np.ndarray) -> np.ndarray:
    """A rotation about the origin turned into the same rotation about `centre`."""
    M = np.array(R, dtype=float)
    M[:3, 3] = centre - M[:3, :3] @ centre
    return M


class _Gizmo:
    """Mouse plumbing shared by both gizmos."""
    EVENTS = ("LeftButtonPressEvent", "MouseMoveEvent", "LeftButtonReleaseEvent")

    def __init__(self, plotter, on_rotated) -> None:
        self.plotter = plotter
        self.on_rotated = on_rotated          # called with a 4x4 matrix when the user finished a rotation
        self._tags: dict[str, int] = {}
        self._actors: dict[str, object] = {}
        self._picker = vtkCellPicker()
        self._picker.SetTolerance(0.006)
        self._picker.PickFromListOn()
        self.active = False

    # ---- lifecycle --------------------------------------------------------------------------
    def attach(self) -> None:
        if self._tags:
            return
        iren = self.plotter.iren.interactor
        for ev in self.EVENTS:
            self._tags[ev] = iren.AddObserver(ev, self._dispatch, 1.0)
        self.active = True

    def detach(self) -> None:
        iren = self.plotter.iren.interactor
        for tag in self._tags.values():
            iren.RemoveObserver(tag)
        self._tags.clear()
        self.active = False
        self.clear()

    def clear(self) -> None:
        for a in list(self._actors.values()):
            self.plotter.remove_actor(a, render=False)
        self._actors.clear()
        self._picker.InitializePickList()
        tip = getattr(self, "_tip", None)
        if tip is not None:
            self.plotter.remove_actor(tip, render=False)
            self._tip = None
        self.plotter.render()

    def set_visible(self, on: bool) -> None:
        for a in self._actors.values():
            a.SetVisibility(bool(on))
        self.plotter.render()

    # ---- events -------------------------------------------------------------------------------
    def _dispatch(self, obj, event) -> None:
        handler = {"LeftButtonPressEvent": self.on_press, "MouseMoveEvent": self.on_move,
                   "LeftButtonReleaseEvent": self.on_release}[event]
        if handler():
            obj.GetCommand(self._tags[event]).AbortFlagOn()

    def on_press(self) -> bool:
        return False

    def on_move(self) -> bool:
        return False

    def on_release(self) -> bool:
        return False

    # ---- helpers ------------------------------------------------------------------------------
    def _add(self, name: str, mesh: pv.PolyData, pickable: bool = False, **kw) -> object:
        actor = self.plotter.add_mesh(mesh, name=name, reset_camera=False, **kw)
        actor.SetPickable(bool(pickable))
        self._actors[name] = actor
        if pickable:
            self._picker.AddPickList(actor)
        return actor

    def _remove(self, name: str) -> None:
        a = self._actors.pop(name, None)
        if a is not None:
            self.plotter.remove_actor(a, render=False)

    def mouse(self) -> tuple[int, int]:
        return self.plotter.iren.interactor.GetEventPosition()

    def pick(self) -> str | None:
        """Name of the gizmo actor under the cursor, or None."""
        x, y = self.mouse()
        if not self._picker.Pick(x, y, 0, self.plotter.renderer):
            return None
        hit = self._picker.GetActor()
        for name, a in self._actors.items():
            if a is hit:
                return name
        return None

    def ray(self) -> tuple[np.ndarray, np.ndarray]:
        """World-space ray (origin, unit direction) through the cursor."""
        x, y = self.mouse()
        ren = self.plotter.renderer
        pts = []
        for z in (0.0, 1.0):
            ren.SetDisplayPoint(float(x), float(y), z)
            ren.DisplayToWorld()
            w = ren.GetWorldPoint()
            pts.append(np.array(w[:3], dtype=float) / (w[3] if w[3] else 1.0))
        return pts[0], _unit(pts[1] - pts[0])


# ======================================================================================================
class RotateGizmo(_Gizmo):
    def __init__(self, plotter, get_model_actor, on_rotated, on_preview=None) -> None:
        super().__init__(plotter, on_rotated)
        self.get_model_actor = get_model_actor
        self.on_preview = on_preview          # called with the live 4x4 while dragging
        self._tip = None
        self.centre = np.zeros(3)
        self.radius = 10.0
        self._hover: int | None = None
        self._drag: int | None = None
        self._start_theta = 0.0
        self._angle = 0.0

    # ---- build --------------------------------------------------------------------------------
    def build(self, bounds: np.ndarray) -> None:
        self.clear()
        lo, hi = np.asarray(bounds, dtype=float)
        self.centre = (lo + hi) / 2
        self.radius = float(np.linalg.norm(hi - lo)) / 2 + OFFSET_MM
        R, c = self.radius, self.centre
        tube = max(R * 0.010, 0.25)
        ang = np.linspace(0.0, 2 * math.pi, SCALE_STEPS, endpoint=False)
        for i in range(3):
            axis, e1, e2 = _axes_basis(i)
            ring_pts = c + R * (np.outer(np.cos(ang), e1) + np.outer(np.sin(ang), e2))
            ring = pv.lines_from_points(ring_pts, close=True).tube(radius=tube, n_sides=10)
            self._add(f"ring{i}", ring, pickable=True, color=AXIS_COLOUR[i], lighting=False)
            # Grabber: a double arrow on the ring at angle 0, pointing along the tangent (e2)
            g = c + R * (1.0 + GRABBER_OFFSET) * e1
            h = max(R * 0.09, 1.0)
            cone_a = pv.Cone(center=g + e2 * h * 0.55, direction=e2, height=h, radius=h * 0.45, resolution=16)
            cone_b = pv.Cone(center=g - e2 * h * 0.55, direction=-e2, height=h, radius=h * 0.45, resolution=16)
            grab = cone_a.merge(cone_b)
            self._add(f"grab{i}", grab, pickable=True, color=AXIS_COLOUR[i], lighting=True, smooth_shading=False)
            # Scale ticks: shown only while this ring is hovered or dragged
            seg = []
            for k, a in enumerate(ang):
                d = np.cos(a) * e1 + np.sin(a) * e2
                outer = R * (1.0 + (SCALE_LONG_TOOTH if k % SCALE_LONG_EVERY == 0 else 0.5 * SCALE_LONG_TOOTH))
                seg.append(c + R * d)
                seg.append(c + outer * d)
            ticks = pv.line_segments_from_points(np.asarray(seg))
            t = self._add(f"ticks{i}", ticks, color=AXIS_COLOUR[i], line_width=1.5, lighting=False)
            t.SetVisibility(False)
            # Snap spokes: the eight 45 degree directions, drawn from R/3 to 2R/3 (the coarse snap band)
            seg = []
            for k in range(SNAP_REGIONS):
                a = 2 * math.pi * k / SNAP_REGIONS
                d = np.cos(a) * e1 + np.sin(a) * e2
                seg.append(c + R / 3.0 * d)
                seg.append(c + 2.0 * R / 3.0 * d)
            sp = self._add(f"spokes{i}", pv.line_segments_from_points(np.asarray(seg)), color=AXIS_COLOUR[i],
                           line_width=1.2, lighting=False)
            sp.SetVisibility(False)
        self.plotter.render()

    # ---- geometry -----------------------------------------------------------------------------
    def _local(self, i: int) -> tuple[float, float]:
        """Cursor position in the ring plane as (x, y) in the (e1, e2) basis, relative to the centre."""
        axis, e1, e2 = _axes_basis(i)
        o, d = self.ray()
        denom = float(d @ axis)
        if abs(denom) < 1e-4:
            p = o - axis * float((o - self.centre) @ axis)      # ray parallel to the plane: project its origin
        else:
            t = float(((self.centre - o) @ axis) / denom)
            p = o + t * d
        v = p - self.centre
        return float(v @ e1), float(v @ e2)

    def _rotation(self, i: int, angle: float) -> np.ndarray:
        axis = np.eye(3)[i]
        return trimesh.transformations.rotation_matrix(angle, axis, point=self.centre)

    # ---- events -------------------------------------------------------------------------------
    def _axis_of(self, name: str | None) -> int | None:
        if name and (name.startswith("ring") or name.startswith("grab")):
            return int(name[-1])
        return None

    def _style(self, i: int | None, dragging: bool = False) -> None:
        """Ring i hovered (brighter) or dragged (white scale, spokes and ring; the grabber keeps its colour)."""
        for j in range(3):
            active = j == i
            drag_col = brand.hex_to_rgb01(brand.GIZMO_DRAG)    # white on the dark theme as Orca, navy on the light one
            ring_col = (drag_col if dragging else AXIS_HOVER[j]) if active else AXIS_COLOUR[j]
            for prefix in ("ring", "ticks", "spokes"):
                a = self._actors.get(f"{prefix}{j}")
                if a is not None:
                    a.GetProperty().SetColor(*ring_col)
            g = self._actors.get(f"grab{j}")
            if g is not None:
                g.GetProperty().SetColor(*(AXIS_HOVER[j] if active else AXIS_COLOUR[j]))
            for prefix in ("ticks", "spokes"):
                a = self._actors.get(f"{prefix}{j}")
                if a is not None:
                    a.SetVisibility(active)
        self._hover = i
        self.plotter.render()

    def _set_hover(self, i: int | None) -> None:
        if i == self._hover or self._drag is not None:
            return
        self._style(i)

    def on_press(self) -> bool:
        i = self._axis_of(self.pick())
        if i is None:
            return False
        x, y = self._local(i)
        self._drag = i
        self._start_theta = math.atan2(y, x)
        self._angle = 0.0
        self._style(i, dragging=True)
        return True

    def on_move(self) -> bool:
        if self._drag is None:
            self._set_hover(self._axis_of(self.pick()))
            return False
        i = self._drag
        x, y = self._local(i)
        theta = math.atan2(y, x) - self._start_theta
        theta = theta % (2 * math.pi)                                 # 0 to 360, as Orca shows it
        dist = math.hypot(x, y)
        R = self.radius
        if R / 3.0 <= dist <= 2.0 * R / 3.0:
            step = 2 * math.pi / SNAP_REGIONS
            theta = step * round(theta / step)
        elif R <= dist <= R * (1.0 + SCALE_LONG_TOOTH):
            step = 2 * math.pi / SCALE_STEPS
            theta = step * round(theta / step)
        self._angle = theta
        M = self._rotation(i, theta)
        actor = self.get_model_actor()
        if actor is not None:
            actor.user_matrix = M
        grab = self._actors.get(f"grab{i}")
        if grab is not None:
            grab.user_matrix = M
        self._draw_arc(i, theta)
        self._show_tip(f"{'XYZ'[i]}: {math.degrees(theta):.2f}")
        if self.on_preview is not None:
            self.on_preview(M)
        self.plotter.render()
        return True

    def _show_tip(self, text: str) -> None:
        """A small value box that follows the cursor (Orca shows "X: 225.00" next to the mouse)."""
        x, y = self.mouse()
        if self._tip is None:
            self._tip = self.plotter.add_text(text, position=(x + 16, y - 30), font_size=9, color="white",
                                              name="gizmo_tip", shadow=False)
            tp = self._tip.GetTextProperty()
            tp.SetBackgroundColor(0.16, 0.18, 0.22)
            tp.SetBackgroundOpacity(0.9)
            tp.SetFrame(True)
            tp.SetFrameColor(0.16, 0.18, 0.22)
            tp.SetFrameWidth(4)
            tp.SetFontFamilyToArial()
        else:
            self._tip.SetInput(text)
            self._tip.SetPosition(x + 16, y - 30)

    def on_release(self) -> bool:
        if self._drag is None:
            return False
        i, angle = self._drag, self._angle
        self._drag = None
        actor = self.get_model_actor()
        if actor is not None:
            actor.user_matrix = np.eye(4)
        grab = self._actors.get(f"grab{i}")
        if grab is not None:
            grab.user_matrix = np.eye(4)
        self._remove("arc")
        self._remove("spoke")
        if self._tip is not None:
            self.plotter.remove_actor(self._tip, render=False)
            self._tip = None
        self._style(self._axis_of(self.pick()))
        self.plotter.render()
        if abs(angle) > 1e-9:
            self.on_rotated(self._rotation(i, angle))
        return True

    def _draw_arc(self, i: int, theta: float) -> None:
        axis, e1, e2 = _axes_basis(i)
        c, R = self.centre, self.radius * (1.0 + GRABBER_OFFSET)
        self._remove("arc")
        self._remove("spoke")
        n = max(int(abs(theta) / (2 * math.pi) * ANGLE_RESOLUTION * 2), 2)
        a = np.linspace(0.0, theta, n)
        pts = c + R * (np.outer(np.cos(a), e1) + np.outer(np.sin(a), e2))
        self._add("arc", pv.lines_from_points(pts), color=AXIS_COLOUR[i], line_width=2.5, lighting=False)
        end = c + R * (math.cos(theta) * e1 + math.sin(theta) * e2)
        self._add("spoke", pv.line_segments_from_points(np.array([c, c + R * e1, c, end])), color=GREY,
                  line_width=1.0, lighting=False)


# ======================================================================================================
class LayOnFaceGizmo(_Gizmo):
    def __init__(self, plotter, on_rotated) -> None:
        super().__init__(plotter, on_rotated)
        self.centre = np.zeros(3)
        self._normals: dict[str, np.ndarray] = {}
        self._hover: str | None = None
        self._pressed: str | None = None

    def build(self, mesh: trimesh.Trimesh) -> None:
        self.clear()
        self._normals.clear()
        self._hover = None
        lo, hi = mesh.bounds
        self.centre = (np.asarray(lo) + np.asarray(hi)) / 2
        try:
            hull = mesh.convex_hull
        except Exception:
            return
        key = np.round(hull.face_normals, 2)
        _uniq, inv = np.unique(key, axis=0, return_inverse=True)
        inv = inv.ravel()
        areas = np.bincount(inv, weights=hull.area_faces)
        min_area = max(1.0, FACE_MIN_AREA_FRACTION * float(areas.sum()))
        order = [i for i in np.argsort(-areas) if areas[i] >= min_area][:FACE_MAX]
        from scipy.spatial import ConvexHull
        for j, g in enumerate(order):
            tris = np.flatnonzero(inv == g)
            n = _unit(hull.face_normals[tris].mean(axis=0))
            verts = hull.vertices[np.unique(hull.faces[tris].ravel())]
            e1 = _unit(np.cross(n, [0, 0, 1.0]) if abs(n[2]) < 0.9 else np.cross(n, [1.0, 0, 0]))
            e2 = np.cross(n, e1)
            uv = np.column_stack([(verts - self.centre) @ e1, (verts - self.centre) @ e2])
            if len(uv) < 3:
                continue
            try:
                outline = verts[ConvexHull(uv).vertices]
            except Exception:
                continue
            centroid = outline.mean(axis=0)
            outline = FACE_SHRINK * outline + (1.0 - FACE_SHRINK) * centroid + n * FACE_LIFT_MM
            k = len(outline)
            poly = pv.PolyData(outline, faces=np.concatenate([[k], np.arange(k)])).triangulate()
            name = f"face{j}"
            self._add(name, poly, pickable=True, color=brand.SKY, opacity=0.45, lighting=False)
            self._add(name + "_edge", pv.lines_from_points(outline, close=True), color=brand.BLUE, line_width=1.5,
                      lighting=False)
            self._normals[name] = n
        self.plotter.render()

    def _set_hover(self, name: str | None) -> None:
        if name == self._hover:
            return
        for nm in self._normals:
            hovered = nm == name
            p = self._actors[nm].GetProperty()
            p.SetColor(*brand.hex_to_rgb01(brand.NAVY if hovered else brand.SKY))
            p.SetOpacity(0.85 if hovered else 0.45)
            e = self._actors[nm + "_edge"].GetProperty()
            e.SetColor(*((1.0, 1.0, 1.0) if hovered else brand.hex_to_rgb01(brand.BLUE)))
            e.SetLineWidth(2.5 if hovered else 1.5)
        self._hover = name
        self.plotter.render()

    def on_move(self) -> bool:
        if self._pressed is None:
            self._set_hover(self.pick())
        return False

    def on_press(self) -> bool:
        hit = self.pick()
        if hit is None:
            return False
        self._pressed = hit
        return True

    def on_release(self) -> bool:
        if self._pressed is None:
            return False
        pressed, self._pressed = self._pressed, None
        if self.pick() != pressed:
            return True
        n = self._normals.get(pressed)
        if n is None:
            return True
        down = np.array([0.0, 0.0, -1.0])
        if float(n @ down) > 0.99999:
            return True                                  # already on the plate
        if float(n @ down) < -0.99999:
            R = trimesh.transformations.rotation_matrix(math.pi, [1.0, 0.0, 0.0])
        else:
            R = trimesh.geometry.align_vectors(n, down)
        self.on_rotated(_about(np.asarray(R, dtype=float), self.centre))
        return True
