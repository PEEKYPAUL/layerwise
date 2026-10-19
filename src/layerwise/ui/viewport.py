"""The right-hand 3D view: a pyvista/VTK interactor showing the model, a build plate, and rule colouring."""
from __future__ import annotations

import numpy as np
import pyvista as pv
from pyvistaqt import QtInteractor
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from layerwise import brand
from layerwise.model import LoadedModel
from layerwise.rules import PrinterProfile, RuleResult, Severity
from layerwise.ui.gizmos import LayOnFaceGizmo, RotateGizmo
from layerwise.ui.transform_panel import TransformPanel
from layerwise.ui.viewcube import ViewCube

SEVERITY_RGB = {
    int(Severity.NEUTRAL): brand.hex_to_rgb01(brand.NEUTRAL),
    int(Severity.OK): brand.hex_to_rgb01(brand.OK),
    int(Severity.WARN): brand.hex_to_rgb01(brand.WARN),
    int(Severity.FAIL): brand.hex_to_rgb01(brand.FAIL),
}


# The drawn plate follows the model: its side is the model's larger footprint dimension plus this margin,
# so every part sits on a plate with room around it whatever printer profile is selected. The profile's
# bed size still drives the bed-fit check in rule 10.
PLATE_MARGIN_MM = 40.0


class Viewport(QWidget):
    modelRotated = Signal(object)     # 4x4 numpy matrix: the user turned the part with a gizmo
    rotationPreview = Signal(object)  # 4x4 numpy matrix: live while a ring is being dragged

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.plotter = QtInteractor(self)
        self.plotter.set_background(brand.VIEW_BOTTOM, top=brand.VIEW_TOP)
        self.plotter.enable_anti_aliasing("msaa")
        self._axes = self.plotter.add_axes(line_width=2, color=brand.GREY)
        from PySide6.QtWidgets import QVBoxLayout
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.plotter.interactor)

        self._model_actor = None
        self._plate_actor = None
        self._plate_grid_actor = None
        self._highlight_actor = None
        self._lines_actor = None
        self._poly: pv.PolyData | None = None
        self._bounds = None
        self._profile = PrinterProfile()
        self._model: LoadedModel | None = None
        self._mode: str | None = None          # None, "rotate" or "lay"
        self._wireframe = False
        self._gizmo_rotate = RotateGizmo(self.plotter, lambda: self._model_actor, self.modelRotated.emit,
                                         self.rotationPreview.emit)
        self._gizmo_lay = LayOnFaceGizmo(self.plotter, self.modelRotated.emit)
        # Fusion-style view cube, top right: click a face, edge or corner to snap the camera
        self.viewcube = ViewCube(self.plotter, self.view_direction, self.reset_camera)
        # Orca-style transform panel floating over the top-left corner, shown while the rotate gizmo is on
        self.transform_panel = TransformPanel(self)
        self.transform_panel.move(12, 12)
        self.transform_panel.hide()
        self.transform_panel.raise_()

    # ---- model ------------------------------------------------------------------------
    def set_model(self, model: LoadedModel | None, profile: PrinterProfile) -> None:
        self._profile = profile
        self.set_mode(None)
        self._model = model
        self.clear_highlight()
        if self._model_actor is not None:
            self.plotter.remove_actor(self._model_actor, render=False)
            self._model_actor = None
        self._poly = None
        self._bounds = None
        if model is None:
            self.plotter.render()
            return
        self._bounds = model.bounds
        faces = np.hstack([np.full((len(model.mesh.faces), 1), 3), model.mesh.faces]).astype(np.int64)
        self._poly = pv.PolyData(np.asarray(model.mesh.vertices, dtype=np.float64), faces)
        self._model_actor = self.plotter.add_mesh(
            self._poly, color=brand.NEUTRAL, smooth_shading=False, show_edges=False,
            specular=0.25, specular_power=20, ambient=0.25, diffuse=0.8, name="model",
        )
        self._model_actor.SetPickable(True)
        self._apply_representation()
        self.set_plate(profile, model)
        self.reset_camera()

    def refresh_model(self, model: LoadedModel) -> None:
        """The mesh moved (a rotation was applied): update the points in place and keep the camera."""
        if self._poly is None or model is None:
            return
        self._model = model
        self._bounds = model.bounds
        self._poly.points = np.asarray(model.mesh.vertices, dtype=np.float64)
        self.set_plate(self._profile, model)
        self._build_gizmo()

    def colour_by(self, result: RuleResult | None) -> None:
        """Paint the model by a rule's per-triangle categories, or back to neutral."""
        if self._poly is None or self._model_actor is None:
            return
        if result is None or result.categories is None:
            self.plotter.remove_actor(self._model_actor, render=False)
            self._model_actor = self.plotter.add_mesh(
                self._poly, color=brand.NEUTRAL, smooth_shading=False, specular=0.25,
                specular_power=20, ambient=0.25, diffuse=0.8, name="model")
            self._apply_representation()
            self.plotter.render()
            return
        cats = np.asarray(result.categories, dtype=np.int8)
        rgb = np.empty((len(cats), 3), dtype=np.float32)
        for sev, col in SEVERITY_RGB.items():
            rgb[cats == sev] = col
        self._poly.cell_data["rgb"] = rgb
        self.plotter.remove_actor(self._model_actor, render=False)
        self._model_actor = self.plotter.add_mesh(
            self._poly, scalars="rgb", rgb=True, smooth_shading=False, specular=0.2,
            specular_power=20, ambient=0.3, diffuse=0.8, name="model")
        self._apply_representation()
        self.plotter.render()

    def set_wireframe(self, on: bool) -> None:
        """Draw the model as its triangle edges (still coloured per face) or as solid faces."""
        self._wireframe = bool(on)
        self._apply_representation()
        self.plotter.render()

    def _apply_representation(self) -> None:
        if self._model_actor is None:
            return
        prop = self._model_actor.GetProperty()
        if self._wireframe:
            prop.SetRepresentationToWireframe()
            prop.SetLineWidth(1.2)
        else:
            prop.SetRepresentationToSurface()

    # ---- build plate --------------------------------------------------------------------
    def set_plate(self, profile: PrinterProfile, model: LoadedModel | None = None) -> None:
        self._profile = profile
        for a in (self._plate_actor, self._plate_grid_actor):
            if a is not None:
                self.plotter.remove_actor(a, render=False)
        bx, by = profile.bed_x_mm, profile.bed_y_mm
        # Centre the plate under the model's footprint so STEP parts away from the origin still sit on it,
        # and size it to the part plus a margin so it always fits with room to spare
        cx, cy = 0.0, 0.0
        if model is not None:
            lo, hi = model.bounds
            cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
            side = float(max(hi[0] - lo[0], hi[1] - lo[1])) + PLATE_MARGIN_MM
            side = max(10.0 * np.ceil(side / 10.0), 20.0)   # whole grid squares
            bx = by = side
        plate = pv.Plane(center=(cx, cy, -0.05), direction=(0, 0, 1), i_size=bx, j_size=by, i_resolution=1, j_resolution=1)
        self._plate_actor = self.plotter.add_mesh(plate, color=brand.PLATE, opacity=0.9, name="plate", lighting=False,
                                                  culling="back")
        step = 10.0
        nx, ny = max(int(bx // step), 1), max(int(by // step), 1)
        grid = pv.Plane(center=(cx, cy, 0.0), direction=(0, 0, 1), i_size=bx, j_size=by, i_resolution=nx, j_resolution=ny)
        self._plate_grid_actor = self.plotter.add_mesh(
            grid, style="wireframe", color=brand.GRID, line_width=1, opacity=0.6, name="plate_grid", lighting=False,
            culling="back")
        for a in (self._plate_actor, self._plate_grid_actor):
            a.SetPickable(False)
        self.plotter.render()

    # ---- highlight + camera --------------------------------------------------------------
    def highlight(self, triangles: np.ndarray | None, centroid: np.ndarray | None = None,
                  lines: np.ndarray | None = None) -> None:
        self.clear_highlight()
        if self._poly is None:
            return
        if triangles is not None and len(triangles) > 0:
            sub = self._poly.extract_cells(np.asarray(triangles, dtype=np.int64))
            self._highlight_actor = self.plotter.add_mesh(
                sub, style="wireframe", color=brand.HIGHLIGHT, line_width=3, name="highlight", lighting=False)
            self._highlight_actor.SetPickable(False)
        if lines is not None and len(lines) > 0:
            pts = np.asarray(lines, dtype=float).reshape(-1, 3)
            seg = pv.line_segments_from_points(pts)
            self._lines_actor = self.plotter.add_mesh(
                seg, color=brand.HIGHLIGHT, line_width=4, name="finding_lines", lighting=False, render_lines_as_tubes=True)
            self._lines_actor.SetPickable(False)
        if centroid is not None:
            self.fly_to(centroid)
        self.plotter.render()

    def clear_highlight(self) -> None:
        for attr in ("_highlight_actor", "_lines_actor"):
            a = getattr(self, attr)
            if a is not None:
                self.plotter.remove_actor(a, render=False)
                setattr(self, attr, None)

    def fly_to(self, point: np.ndarray) -> None:
        cam = self.plotter.camera
        pos = np.asarray(cam.position)
        focal = np.asarray(cam.focal_point)
        offset = pos - focal
        cam.focal_point = tuple(point)
        cam.position = tuple(point + offset)
        self.plotter.render()

    def _frame(self) -> None:
        """Fit the camera to the model (with a margin), or to everything when no model is loaded."""
        if self._bounds is None:
            self.plotter.reset_camera()
            return
        lo, hi = self._bounds
        pad = 0.15 * float(max(hi - lo))
        self.plotter.reset_camera(bounds=(lo[0] - pad, hi[0] + pad, lo[1] - pad, hi[1] + pad, lo[2] - pad, hi[2] + pad))

    def reset_camera(self) -> None:
        self.plotter.view_isometric()
        self.plotter.camera.up = (0, 0, 1)
        self._frame()
        self.plotter.render()

    def view_direction(self, direction, viewup=(0.0, 0.0, 1.0)) -> None:
        """Look at the model from `direction` (the camera sits on that side), framed on the model."""
        self.plotter.view_vector(tuple(float(v) for v in direction), viewup=tuple(float(v) for v in viewup))
        self._frame()
        self.plotter.render()

    def view_from(self, which: str) -> None:
        views = {
            "iso": self.plotter.view_isometric,
            "top": self.plotter.view_xy,
            "front": lambda: self.plotter.view_xz(negative=True),
            "back": self.plotter.view_xz,
            "right": self.plotter.view_yz,
            "left": lambda: self.plotter.view_yz(negative=True),
            "under": lambda: self.plotter.view_vector((1.0, -1.0, -0.8), viewup=(0.0, 0.0, 1.0)),
        }
        views.get(which, self.plotter.view_isometric)()
        if which in ("iso", "under"):
            self.plotter.camera.up = (0, 0, 1)
        self._frame()
        self.plotter.render()

    def screenshot(self, path: str) -> None:
        self.plotter.screenshot(path)

    # ---- gizmos --------------------------------------------------------------------------
    def set_mode(self, mode: str | None) -> None:
        """None: plain orbiting. "rotate": the three-ring rotate gizmo. "lay": click a flat face to seat it."""
        if mode == self._mode:
            return
        self._gizmo_rotate.detach()
        self._gizmo_lay.detach()
        self._mode = mode if self._model is not None else None
        self.transform_panel.setVisible(self._mode == "rotate")
        self.transform_panel.raise_()
        self._build_gizmo()

    def mode(self) -> str | None:
        return self._mode

    def _build_gizmo(self) -> None:
        if self._model is None or self._mode is None:
            return
        if self._mode == "rotate":
            self._gizmo_rotate.attach()
            self._gizmo_rotate.build(self._model.bounds)
        elif self._mode == "lay":
            self._gizmo_lay.attach()
            self._gizmo_lay.build(self._model.mesh)

    def apply_theme(self, current_result: RuleResult | None = None) -> None:
        """Re-read the brand colours: background, plate, grid, the neutral model colour, the transform panel."""
        self.plotter.set_background(brand.VIEW_BOTTOM, top=brand.VIEW_TOP)
        self.set_plate(self._profile, self._model)
        self.colour_by(current_result)
        self.transform_panel.setStyleSheet(brand.STYLESHEET)
        self.viewcube.apply_theme()
        self.plotter.render()

    def gizmos_visible(self, on: bool) -> None:
        """Hide the gizmo actors and the view cube (report captures) and show them again afterwards."""
        for g in (self._gizmo_rotate, self._gizmo_lay):
            if g.active:
                g.set_visible(on)
        self.viewcube.set_visible(on)
