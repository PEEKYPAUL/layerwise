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
    modelRotated = Signal(object)   # 4x4 numpy matrix: the user dragged the part (mouse-rotate mode)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.plotter = QtInteractor(self)
        self.plotter.set_background(brand.PAPER, top="#EEF2F8")
        self.plotter.enable_anti_aliasing("msaa")
        self.plotter.add_axes(line_width=2, color=brand.GREY)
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
        self._rotate_mode = False
        self._actor_style = None

    # ---- model ------------------------------------------------------------------------
    def set_model(self, model: LoadedModel | None, profile: PrinterProfile) -> None:
        self._profile = profile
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
        self.set_plate(profile, model)
        self.reset_camera()

    def refresh_model(self, model: LoadedModel) -> None:
        """The mesh moved (a rotation was applied): update the points in place and keep the camera."""
        if self._poly is None or model is None:
            return
        self._bounds = model.bounds
        self._poly.points = np.asarray(model.mesh.vertices, dtype=np.float64)
        self.set_plate(self._profile, model)

    def colour_by(self, result: RuleResult | None) -> None:
        """Paint the model by a rule's per-triangle categories, or back to neutral."""
        if self._poly is None or self._model_actor is None:
            return
        if result is None or result.categories is None:
            self.plotter.remove_actor(self._model_actor, render=False)
            self._model_actor = self.plotter.add_mesh(
                self._poly, color=brand.NEUTRAL, smooth_shading=False, specular=0.25,
                specular_power=20, ambient=0.25, diffuse=0.8, name="model")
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
        self.plotter.render()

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
        self._plate_actor = self.plotter.add_mesh(plate, color="#D9DEE8", opacity=0.9, name="plate", lighting=False,
                                                  culling="back")
        step = 10.0
        nx, ny = max(int(bx // step), 1), max(int(by // step), 1)
        grid = pv.Plane(center=(cx, cy, 0.0), direction=(0, 0, 1), i_size=bx, j_size=by, i_resolution=nx, j_resolution=ny)
        self._plate_grid_actor = self.plotter.add_mesh(
            grid, style="wireframe", color=brand.LIGHT_GREY, line_width=1, opacity=0.6, name="plate_grid", lighting=False,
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
                sub, style="wireframe", color=brand.NAVY, line_width=3, name="highlight", lighting=False)
            self._highlight_actor.SetPickable(False)
        if lines is not None and len(lines) > 0:
            pts = np.asarray(lines, dtype=float).reshape(-1, 3)
            seg = pv.line_segments_from_points(pts)
            self._lines_actor = self.plotter.add_mesh(
                seg, color=brand.NAVY, line_width=4, name="finding_lines", lighting=False, render_lines_as_tubes=True)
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

    # ---- rotate the part with the mouse ---------------------------------------------------
    def set_rotate_mode(self, on: bool) -> None:
        """On: left-drag turns the part instead of the camera (VTK's trackball-actor style). Each drag ends
        with the part's new pose handed out through modelRotated so the mesh takes it and the rules re-run."""
        if on == self._rotate_mode:
            return
        self._rotate_mode = on
        if on:
            self.plotter.enable_trackball_actor_style()
            style = self.plotter.iren.interactor.GetInteractorStyle()
            style.AddObserver("EndInteractionEvent", self._on_drag_end)
            self._actor_style = style
        else:
            self._actor_style = None
            self.plotter.enable_trackball_style()
        self.plotter.render()

    def rotate_mode(self) -> bool:
        return self._rotate_mode

    def _on_drag_end(self, *_args) -> None:
        if self._model_actor is None:
            return
        m = self._model_actor.GetMatrix()
        M = np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)], dtype=float)
        if np.allclose(M, np.eye(4), atol=1e-9):
            return
        # Drop any scale a right-button drag added: nearest pure rotation, translation kept
        u, _sv, vt = np.linalg.svd(M[:3, :3])
        R = u @ vt
        if np.linalg.det(R) < 0:
            u[:, -1] *= -1
            R = u @ vt
        M[:3, :3] = R
        # Reset the actor's pose; the mesh itself takes the transform
        self._model_actor.SetUserMatrix(None)
        self._model_actor.SetPosition(0.0, 0.0, 0.0)
        self._model_actor.SetOrientation(0.0, 0.0, 0.0)
        self._model_actor.SetScale(1.0, 1.0, 1.0)
        self._model_actor.SetOrigin(0.0, 0.0, 0.0)
        self.modelRotated.emit(M)
