"""A Fusion 360 style view cube in the top-right corner of the viewport.

Six textured quads (FRONT, BACK, LEFT, RIGHT, TOP, BOTTOM) drawn in their own renderer layer so the cube
keeps the same size on screen and always shows the current camera orientation. Each label is rendered
onto its face the right way up for that face's view, so no text is ever mirrored. Click a face, an edge
or a corner to snap the camera to that direction (a corner gives an isometric view). The cube's renderer
is not interactive, so orbiting in the corner is unchanged; the click is caught by observers registered
with a higher priority than the camera style.
"""
from __future__ import annotations

import numpy as np
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkActor, vtkCellPicker, vtkPolyDataMapper, vtkRenderer

from layerwise import brand

SIZE_PX = 118      # on-screen size of the cube's viewport
MARGIN_PX = 10
TEX_PX = 160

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


class ViewCube:
    def __init__(self, plotter, on_snap) -> None:
        self.plotter = plotter
        self.on_snap = on_snap                 # called with (direction, viewup), both 3-vectors
        self._press: tuple[int, int] | None = None
        self._tags: dict[str, int] = {}
        self._hover: vtkActor | None = None
        self._faces: list[vtkActor] = []
        self._labels: dict[int, str] = {}

        win = plotter.render_window
        self.renderer = vtkRenderer()
        self.renderer.SetLayer(1)
        self.renderer.InteractiveOff()
        win.SetNumberOfLayers(max(win.GetNumberOfLayers(), 2))
        win.AddRenderer(self.renderer)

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

        self._picker = vtkCellPicker()
        self._picker.SetTolerance(0.005)
        self._picker.PickFromListOn()
        for a in self._faces:
            self._picker.AddPickList(a)

        cam = self.renderer.GetActiveCamera()
        cam.ParallelProjectionOn()
        cam.SetParallelScale(0.86)           # a unit cube's isometric silhouette just fits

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

    def _inside(self, x: int, y: int) -> bool:
        w, h = self.plotter.render_window.GetSize()
        vx0, vy0, vx1, vy1 = self.renderer.GetViewport()
        return vx0 * w <= x <= vx1 * w and vy0 * h <= y <= vy1 * h

    def set_visible(self, on: bool) -> None:
        for a in self._faces:
            a.SetVisibility(bool(on))

    def visible(self) -> bool:
        return bool(self._faces and self._faces[0].GetVisibility())

    def apply_theme(self) -> None:
        face = brand.PANEL if brand.CURRENT == "dark" else "#E4EAF4"
        for actor in self._faces:
            img = _label_image(self._labels[id(actor)], face, brand.HEADING, brand.LIGHT_GREY)
            actor.SetTexture(pv.Texture(img.copy()))

    # ---- mouse ----------------------------------------------------------------------------------
    def _mouse(self) -> tuple[int, int]:
        return self.plotter.iren.interactor.GetEventPosition()

    def _abort(self, obj, event) -> None:
        obj.GetCommand(self._tags[event]).AbortFlagOn()

    def _pick(self) -> vtkActor | None:
        x, y = self._mouse()
        if not self.visible() or not self._inside(x, y):
            return None
        if not self._picker.Pick(x, y, 0, self.renderer):
            return None
        return self._picker.GetActor()

    def _move_ev(self, obj, event) -> None:
        hit = self._pick()
        if hit is not self._hover:
            if self._hover is not None:
                self._hover.GetProperty().SetColor(1.0, 1.0, 1.0)
            if hit is not None:
                hit.GetProperty().SetColor(*brand.hex_to_rgb01(brand.SKY))
            self._hover = hit
            self.plotter.render()

    def _press_ev(self, obj, event) -> None:
        if self._pick() is not None:
            self._press = self._mouse()
            self._abort(obj, event)

    def _release_ev(self, obj, event) -> None:
        if self._press is None:
            return
        px, py = self._press
        self._press = None
        x, y = self._mouse()
        self._abort(obj, event)
        if abs(x - px) > 4 or abs(y - py) > 4 or self._pick() is None:
            return
        p = np.array(self._picker.GetPickPosition())
        d = np.array([np.sign(c) if abs(c) > 0.33 else 0.0 for c in p])
        if not d.any():
            k = int(np.argmax(np.abs(p)))
            d[k] = np.sign(p[k])
        d = _unit(d)
        up = np.array([0.0, 1.0, 0.0]) if abs(d[2]) > 0.999 else np.array([0.0, 0.0, 1.0])
        self.on_snap(d, up)
