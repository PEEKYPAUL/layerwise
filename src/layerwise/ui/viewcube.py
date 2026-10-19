"""A Fusion 360 style view cube in the top-right corner of the viewport.

What it does, as in Fusion:
- Six textured faces (FRONT, BACK, LEFT, RIGHT, TOP, BOTTOM) drawn in their own renderer layer so the cube
  keeps its size on screen and always shows the camera orientation. Labels are rendered onto the faces the
  right way up for each face's view.
- Hovering highlights the region under the cursor: the middle of a face, an edge band or a corner patch.
  A click snaps the camera to that region's direction (a corner gives an isometric view).
- Click and drag on the cube orbits the view, exactly like dragging in the viewport.
- Four arrows around the cube turn the view by 90 degrees in that direction, two curved arrows at the top
  right roll it by 90 degrees, and the house at the top left goes home (isometric, framed on the model).

The cube's renderer is not interactive, so the camera style ignores that corner; the mouse is caught by
observers registered with a higher priority than the style and the event is aborted when consumed.
"""
from __future__ import annotations

import math

import numpy as np
import pyvista as pv
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from vtkmodules.vtkRenderingCore import (vtkActor, vtkActor2D, vtkCellPicker, vtkCoordinate, vtkPolyDataMapper,
                                         vtkPolyDataMapper2D, vtkRenderer)

from layerwise import brand

SIZE_PX = 150        # on-screen size of the whole widget (cube plus the controls around it)
MARGIN_PX = 10
TEX_PX = 160
REGION_T = 0.33      # on a face of half-size 0.5: |coord| < T is the face middle, beyond is an edge or corner band
ARROW_STEP_DEG = 90.0
ORBIT_DEG_PER_PX = 0.45

# (label, outward normal, up vector as seen when looking at that face from outside)
FACES = (
    ("FRONT", (0, -1, 0), (0, 0, 1)),
    ("BACK", (0, 1, 0), (0, 0, 1)),
    ("LEFT", (-1, 0, 0), (0, 0, 1)),
    ("RIGHT", (1, 0, 0), (0, 0, 1)),
    ("TOP", (0, 0, 1), (0, 1, 0)),
    ("BOTTOM", (0, 0, -1), (0, 1, 0)),
)


def _unit(v):
    v = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def _label_image(text: str, face_rgb: str, text_rgb: str, edge_rgb: str) -> np.ndarray:
    """A square RGBA image with the label centred, read left to right, top row first."""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGBA", (TEX_PX, TEX_PX), face_rgb)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, TEX_PX - 1, TEX_PX - 1], outline=edge_rgb, width=3)
    font = None
    for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            font = ImageFont.truetype(name, 34 if len(text) <= 4 else 28)
            break
        except OSError:
            continue
    if font is None:
        font = ImageFont.load_default()
    box = d.textbbox((0, 0), text, font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    d.text(((TEX_PX - w) / 2 - box[0], (TEX_PX - h) / 2 - box[1]), text, font=font, fill=text_rgb)
    return np.asarray(img)


def _poly2d(polys: list[list[tuple[float, float]]], lines: list[list[tuple[float, float]]] = ()) -> vtkPolyData:
    """2D geometry in normalized viewport coordinates (0..1) for a vtkPolyDataMapper2D."""
    pts = vtkPoints()
    cells_p, cells_l = vtkCellArray(), vtkCellArray()
    for loop in polys:
        ids = [pts.InsertNextPoint(x, y, 0.0) for x, y in loop]
        cells_p.InsertNextCell(len(ids), ids)
    for line in lines:
        ids = [pts.InsertNextPoint(x, y, 0.0) for x, y in line]
        cells_l.InsertNextCell(len(ids), ids)
    pd = vtkPolyData()
    pd.SetPoints(pts)
    if polys:
        pd.SetPolys(cells_p)
    if lines:
        pd.SetLines(cells_l)
    return pd


def _arc(cx: float, cy: float, r: float, a0: float, a1: float, n: int = 14) -> list[tuple[float, float]]:
    return [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in np.linspace(a0, a1, n)]


class ViewCube:
    def __init__(self, plotter, on_snap, on_home) -> None:
        self.plotter = plotter
        self.on_snap = on_snap                 # called with (direction, viewup), both 3-vectors
        self.on_home = on_home                 # called with no arguments
        self._tags: dict[str, int] = {}
        self._press: tuple[int, int] | None = None
        self._last: tuple[int, int] | None = None
        self._dragging = False
        self._pressed_control: str | None = None
        self._hover_region: tuple | None = None
        self._hover_control: str | None = None
        self._faces: list[vtkActor] = []
        self._labels: dict[int, str] = {}
        self._regions: dict[tuple, vtkActor] = {}
        self._controls: dict[str, tuple[vtkActor2D, tuple[float, float, float, float]]] = {}

        win = plotter.render_window
        self.renderer = vtkRenderer()
        self.renderer.SetLayer(1)
        self.renderer.InteractiveOff()
        win.SetNumberOfLayers(max(win.GetNumberOfLayers(), 2))
        win.AddRenderer(self.renderer)

        self._build_faces()
        self._build_regions()
        self._build_controls()

        self._picker = vtkCellPicker()
        self._picker.SetTolerance(0.005)
        self._picker.PickFromListOn()
        for a in self._faces:
            self._picker.AddPickList(a)

        cam = self.renderer.GetActiveCamera()
        cam.ParallelProjectionOn()
        cam.SetParallelScale(1.2)            # the cube fills the middle, the controls sit around it

        self.apply_theme()
        main_cam = plotter.renderer.GetActiveCamera()
        main_cam.AddObserver("ModifiedEvent", self._sync)
        plotter.renderer.AddObserver("StartEvent", self._fit)
        iren = plotter.iren.interactor
        for ev, fn in (("LeftButtonPressEvent", self._press_ev), ("LeftButtonReleaseEvent", self._release_ev),
                       ("MouseMoveEvent", self._move_ev)):
            self._tags[ev] = iren.AddObserver(ev, fn, 1.0)
        self._sync()
        self._fit()

    # ---- geometry -----------------------------------------------------------------------------
    def _build_faces(self) -> None:
        for label, n, up in FACES:
            n, u = _unit(n), _unit(up)
            r = np.cross(u, n)                                   # screen-right when looking at the face
            c = n * 0.5
            pts = np.array([c - r / 2 - u / 2, c + r / 2 - u / 2, c + r / 2 + u / 2, c - r / 2 + u / 2])
            quad = pv.PolyData(pts, faces=[4, 0, 1, 2, 3])
            quad.active_texture_coordinates = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32)
            mapper = vtkPolyDataMapper()
            mapper.SetInputData(quad)
            actor = vtkActor()
            actor.SetMapper(mapper)
            actor.GetProperty().SetLighting(False)
            actor.GetProperty().SetColor(1.0, 1.0, 1.0)
            self.renderer.AddActor(actor)
            self._faces.append(actor)
            self._labels[id(actor)] = label

    def _build_regions(self) -> None:
        """26 hover patches: every face is cut into a 3 x 3 grid; the cells sharing a snap direction (the
        face middle, the two halves of an edge band, the three corner squares) form one patch."""
        spans = {-1: (-0.5, -REGION_T), 0: (-REGION_T, REGION_T), 1: (REGION_T, 0.5)}
        groups: dict[tuple, list[np.ndarray]] = {}
        for _label, n, up in FACES:
            n, u = _unit(n), _unit(up)
            r = np.cross(u, n)
            for su in (-1, 0, 1):
                for sr in (-1, 0, 1):
                    d = tuple(int(v) for v in np.rint(n + su * u + sr * r))
                    u0, u1 = spans[su]
                    r0, r1 = spans[sr]
                    c = n * 0.503
                    quad = np.array([c + u * u0 + r * r0, c + u * u0 + r * r1, c + u * u1 + r * r1, c + u * u1 + r * r0])
                    groups.setdefault(d, []).append(quad)
        for d, quads in groups.items():
            pts = np.vstack(quads)
            faces = np.hstack([[4, 4 * i, 4 * i + 1, 4 * i + 2, 4 * i + 3] for i in range(len(quads))])
            pd = pv.PolyData(pts, faces=faces)
            mapper = vtkPolyDataMapper()
            mapper.SetInputData(pd)
            actor = vtkActor()
            actor.SetMapper(mapper)
            actor.GetProperty().SetLighting(False)
            actor.GetProperty().SetOpacity(0.55)
            actor.SetPickable(False)
            actor.SetVisibility(False)
            self.renderer.AddActor(actor)
            self._regions[d] = actor

    def _build_controls(self) -> None:
        """2D icons in normalized viewport coordinates with their hit rectangles (x0, y0, x1, y1)."""
        c = 0.5
        a, b = 0.015, 0.085            # arrow tip and base distance from the edge
        h = 0.07                        # half of the arrow base
        icons = {
            "left": (_poly2d([[(a, c), (b, c + h), (b, c - h)]]), (0.0, c - 0.12, 0.12, c + 0.12)),
            "right": (_poly2d([[(1 - a, c), (1 - b, c + h), (1 - b, c - h)]]), (0.88, c - 0.12, 1.0, c + 0.12)),
            "up": (_poly2d([[(c, 1 - a), (c + h, 1 - b), (c - h, 1 - b)]]), (c - 0.12, 0.88, c + 0.12, 1.0)),
            "down": (_poly2d([[(c, a), (c + h, b), (c - h, b)]]), (c - 0.12, 0.0, c + 0.12, 0.12)),
            "home": (_poly2d([[(0.04, 0.84), (0.04, 0.92), (0.10, 0.975), (0.16, 0.92), (0.16, 0.84)],
                              [(0.085, 0.84), (0.085, 0.885), (0.115, 0.885), (0.115, 0.84)]]),
                     (0.0, 0.80, 0.2, 1.0)),
        }
        # Roll arrows: two arcs at the top right, each with an arrowhead; the left one rolls anticlockwise
        cx, cy, r = 0.845, 0.845, 0.105
        ccw = _arc(cx, cy, r, 95.0, 160.0)
        cw = _arc(cx, cy, r, 85.0, 20.0)
        head = 0.035
        p = ccw[-1]
        t = (math.cos(math.radians(250.0)), math.sin(math.radians(250.0)))
        nrm = (-t[1], t[0])
        ccw_head = [p, (p[0] - t[0] * head + nrm[0] * head * 0.6, p[1] - t[1] * head + nrm[1] * head * 0.6),
                    (p[0] - t[0] * head - nrm[0] * head * 0.6, p[1] - t[1] * head - nrm[1] * head * 0.6)]
        q = cw[-1]
        t2 = (math.cos(math.radians(-70.0)), math.sin(math.radians(-70.0)))
        nrm2 = (-t2[1], t2[0])
        cw_head = [q, (q[0] - t2[0] * head + nrm2[0] * head * 0.6, q[1] - t2[1] * head + nrm2[1] * head * 0.6),
                   (q[0] - t2[0] * head - nrm2[0] * head * 0.6, q[1] - t2[1] * head - nrm2[1] * head * 0.6)]
        icons["roll_ccw"] = (_poly2d([ccw_head], [ccw]), (0.66, 0.74, 0.845, 1.0))
        icons["roll_cw"] = (_poly2d([cw_head], [cw]), (0.845, 0.74, 1.0, 1.0))

        for name, (pd, rect) in icons.items():
            coord = vtkCoordinate()
            coord.SetCoordinateSystemToNormalizedViewport()
            mapper = vtkPolyDataMapper2D()
            mapper.SetInputData(pd)
            mapper.SetTransformCoordinate(coord)
            actor = vtkActor2D()
            actor.SetMapper(mapper)
            actor.GetProperty().SetLineWidth(2.0)
            self.renderer.AddActor2D(actor)
            self._controls[name] = (actor, rect)

    # ---- layout + camera ---------------------------------------------------------------------
    def _fit(self, *_args) -> None:
        w, h = self.plotter.render_window.GetSize()
        if w <= 0 or h <= 0:
            return
        x1, y1 = w - MARGIN_PX, h - MARGIN_PX
        x0, y0 = x1 - SIZE_PX, y1 - SIZE_PX
        self.renderer.SetViewport(max(x0, 0) / w, max(y0, 0) / h, x1 / w, y1 / h)

    def _sync(self, *_args) -> None:
        main = self.plotter.renderer.GetActiveCamera()
        pos = np.array(main.GetPosition())
        focal = np.array(main.GetFocalPoint())
        d = _unit(focal - pos)
        cam = self.renderer.GetActiveCamera()
        cam.SetFocalPoint(0.0, 0.0, 0.0)
        cam.SetPosition(*(-d * 4.0))
        cam.SetViewUp(*main.GetViewUp())
        self.renderer.ResetCameraClippingRange()

    def _norm(self, x: int, y: int) -> tuple[float, float] | None:
        """Cursor position inside the widget as normalized viewport coordinates, or None when outside."""
        w, h = self.plotter.render_window.GetSize()
        vx0, vy0, vx1, vy1 = self.renderer.GetViewport()
        px0, py0, px1, py1 = vx0 * w, vy0 * h, vx1 * w, vy1 * h
        if not (px0 <= x <= px1 and py0 <= y <= py1):
            return None
        return (x - px0) / max(px1 - px0, 1), (y - py0) / max(py1 - py0, 1)

    def set_visible(self, on: bool) -> None:
        for a in self._faces:
            a.SetVisibility(bool(on))
        for a, _rect in self._controls.values():
            a.SetVisibility(bool(on))
        if not on:
            self._show_region(None)

    def visible(self) -> bool:
        return bool(self._faces and self._faces[0].GetVisibility())

    def apply_theme(self) -> None:
        face = brand.PANEL if brand.CURRENT == "dark" else "#E4EAF4"
        for actor in self._faces:
            img = _label_image(self._labels[id(actor)], face, brand.HEADING, brand.LIGHT_GREY)
            actor.SetTexture(pv.Texture(img.copy()))
        sky = brand.hex_to_rgb01(brand.SKY)
        for actor in self._regions.values():
            actor.GetProperty().SetColor(*sky)
        self._icon_colour = brand.hex_to_rgb01(brand.LIGHT_GREY)
        self._icon_hover = brand.hex_to_rgb01(brand.HEADING)
        for actor, _rect in self._controls.values():
            actor.GetProperty().SetColor(*self._icon_colour)

    # ---- hover state --------------------------------------------------------------------------
    def _show_region(self, d: tuple | None) -> None:
        if d == self._hover_region:
            return
        if self._hover_region is not None:
            self._regions[self._hover_region].SetVisibility(False)
        if d is not None and d in self._regions:
            self._regions[d].SetVisibility(True)
        self._hover_region = d

    def _show_control(self, name: str | None) -> None:
        if name == self._hover_control:
            return
        if self._hover_control is not None:
            self._controls[self._hover_control][0].GetProperty().SetColor(*self._icon_colour)
        if name is not None:
            self._controls[name][0].GetProperty().SetColor(*self._icon_hover)
        self._hover_control = name

    # ---- mouse ----------------------------------------------------------------------------------
    def _mouse(self) -> tuple[int, int]:
        return self.plotter.iren.interactor.GetEventPosition()

    def _abort(self, obj, event) -> None:
        obj.GetCommand(self._tags[event]).AbortFlagOn()

    def _control_at(self, nx: float, ny: float) -> str | None:
        for name, (_actor, (x0, y0, x1, y1)) in self._controls.items():
            if x0 <= nx <= x1 and y0 <= ny <= y1:
                return name
        return None

    def _region_at(self, x: int, y: int) -> tuple | None:
        if not self._picker.Pick(x, y, 0, self.renderer):
            return None
        p = np.array(self._picker.GetPickPosition())
        d = [int(np.sign(c)) if abs(c) > REGION_T else 0 for c in p]
        if not any(d):
            k = int(np.argmax(np.abs(p)))
            d[k] = int(np.sign(p[k]))
        return tuple(d)

    def _move_ev(self, obj, event) -> None:
        x, y = self._mouse()
        if self._dragging or (self._press is not None and self._pressed_control is None):
            # a drag on the cube orbits the main camera
            lx, ly = self._last if self._last else self._press
            dx, dy = x - lx, y - ly
            if not self._dragging and abs(x - self._press[0]) <= 3 and abs(y - self._press[1]) <= 3:
                return
            self._dragging = True
            self._last = (x, y)
            self._show_region(None)
            cam = self.plotter.renderer.GetActiveCamera()
            cam.Azimuth(-dx * ORBIT_DEG_PER_PX)
            cam.Elevation(-dy * ORBIT_DEG_PER_PX)
            cam.OrthogonalizeViewUp()
            self.plotter.renderer.ResetCameraClippingRange()
            self.plotter.render()
            self._abort(obj, event)
            return
        nxy = self._norm(x, y) if self.visible() else None
        if nxy is None:
            changed = self._hover_region is not None or self._hover_control is not None
            self._show_region(None)
            self._show_control(None)
            if changed:
                self.plotter.render()
            return
        control = self._control_at(*nxy)
        region = None if control else self._region_at(x, y)
        changed = control != self._hover_control or region != self._hover_region
        self._show_control(control)
        self._show_region(region)
        if changed:
            self.plotter.render()

    def _press_ev(self, obj, event) -> None:
        x, y = self._mouse()
        nxy = self._norm(x, y) if self.visible() else None
        if nxy is None:
            return
        control = self._control_at(*nxy)
        if control is None and self._region_at(x, y) is None:
            return
        self._press = (x, y)
        self._last = (x, y)
        self._dragging = False
        self._pressed_control = control
        self._abort(obj, event)

    def _release_ev(self, obj, event) -> None:
        if self._press is None:
            return
        x, y = self._mouse()
        press, control, dragged = self._press, self._pressed_control, self._dragging
        self._press = self._last = None
        self._pressed_control = None
        self._dragging = False
        self._abort(obj, event)
        if dragged:
            return
        if control is not None:
            nxy = self._norm(x, y)
            if nxy is not None and self._control_at(*nxy) == control:
                self._activate(control)
            return
        d = self._region_at(x, y)
        if d is None:
            return
        direction = _unit(np.array(d, dtype=float))
        up = np.array([0.0, 1.0, 0.0]) if abs(direction[2]) > 0.999 else np.array([0.0, 0.0, 1.0])
        self.on_snap(direction, up)

    def _activate(self, control: str) -> None:
        cam = self.plotter.renderer.GetActiveCamera()
        if control == "home":
            self.on_home()
            return
        if control == "left":
            cam.Azimuth(ARROW_STEP_DEG)
        elif control == "right":
            cam.Azimuth(-ARROW_STEP_DEG)
        elif control == "up":
            cam.Elevation(-ARROW_STEP_DEG)
        elif control == "down":
            cam.Elevation(ARROW_STEP_DEG)
        elif control == "roll_ccw":
            cam.Roll(ARROW_STEP_DEG)
        elif control == "roll_cw":
            cam.Roll(-ARROW_STEP_DEG)
        cam.OrthogonalizeViewUp()
        self.plotter.renderer.ResetCameraClippingRange()
        self.plotter.render()
