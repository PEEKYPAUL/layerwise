"""The right-hand 3D view: a pyvista/VTK interactor showing the model, a build plate, and rule colouring."""
from __future__ import annotations

import time

import numpy as np
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkActor, vtkCellPicker, vtkPolyDataMapper, vtkRenderer
from pyvistaqt import QtInteractor
from PySide6.QtCore import QPointF, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QWidget

from layerwise import brand
from layerwise.model import LoadedModel
from layerwise.rules import PrinterProfile, RuleResult, Severity
from layerwise.ui.gizmos import LayOnFaceGizmo, RotateGizmo
from layerwise.ui.hover_tip import HoverTip
from layerwise.ui.transform_panel import TransformPanel
from layerwise.ui.preview_overlay import LayerSlider, Legend
from layerwise.ui.viewcube import FACES, ViewCube
from layerwise.slicer import gcode

# The six named sides a view button can ask for, taken from the view cube's own faces: name -> (the side the
# camera sits on, which way is up). One table for both, so a button and the cube cannot disagree.
CUBE_SIDES = {label.lower(): (normal, up) for label, normal, up in FACES}

SEVERITY_RGB = {
    int(Severity.SUPPORT): brand.hex_to_rgb01(brand.SUPPORT),
    int(Severity.NEUTRAL): brand.hex_to_rgb01(brand.NEUTRAL),
    int(Severity.OK): brand.hex_to_rgb01(brand.OK),
    int(Severity.WARN): brand.hex_to_rgb01(brand.WARN),
    int(Severity.FAIL): brand.hex_to_rgb01(brand.FAIL),
}


def _save_icon(colour: str = "#FFFFFF", size: int = 22) -> QIcon:
    """A floppy disk: the save icon everyone still reads."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(colour), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(3.5, 3.5, 15, 15, 2, 2)                  # the body
    p.drawRect(7, 3.5, 8, 5)                                   # the label at the top
    p.drawLine(QPointF(7, 18.5), QPointF(7, 13))               # the shutter at the bottom
    p.drawLine(QPointF(7, 13), QPointF(15, 13))
    p.drawLine(QPointF(15, 13), QPointF(15, 18.5))
    p.end()
    return QIcon(pm)


# The drawn plate follows the model: its side is the model's larger footprint dimension plus this margin,
# so every part sits on a plate with room around it whatever printer profile is selected. The profile's
# bed size still drives the bed-fit check in rule 10.
PLATE_MARGIN_MM = 40.0


class Viewport(QWidget):
    modelRotated = Signal(object)     # 4x4 numpy matrix: the user turned the part with a gizmo
    rotationPreview = Signal(object)  # 4x4 numpy matrix: live while a ring is being dragged
    exportStepRequested = Signal()    # the Export STEP button, bottom right
    compareRequested = Signal()       # the Compare button beside it
    compareModeChanged = Signal(str)  # "original" or "fixed", from the Compare panel
    compareLayoutChanged = Signal(str)  # "overlay" or "side"
    compareOptionsChanged = Signal()  # a tick box on the panel: read compare_bar.options()
    compareStep = Signal(int)         # -1 / +1: the previous or the next changed place
    compareClosed = Signal()          # Back to checks on the Compare panel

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

        self._overlay = self._make_overlay()
        self._model_actor = None
        self._plate_actor = None
        self._plate_grid_actor = None
        self._highlight_actor = None
        self._glow_actor = None
        self._lines_actor = None
        self._accent_actor = None
        self._poly: pv.PolyData | None = None
        self._bounds = None
        self._profile = PrinterProfile()
        self._model: LoadedModel | None = None
        self._mode: str | None = None          # None, "rotate" or "lay"
        self._wireframe = False
        # Hover tip: what the checks say about the face under the cursor
        self._results: dict[str, RuleResult] = {}
        self._titles: dict[str, str] = {}
        self._owners: dict[str, np.ndarray] = {}
        self._tip = HoverTip(self)
        self._tip_face = -1
        self._tip_last = (-10, -10)
        self._tip_time = 0.0
        self._tip_suspended = False
        self._tip_picker = vtkCellPicker()
        self._tip_picker.SetTolerance(0.0005)
        self._tip_picker.PickFromListOn()
        # Passive observers: VTK calls them even while the camera style holds the event focus during a
        # drag, which is the only way to see the button release that ends an orbit.
        iren = self.plotter.iren.interactor
        tags = [iren.AddObserver("MouseMoveEvent", self._tip_move, 0.5)]
        for ev in ("LeftButtonPressEvent", "MiddleButtonPressEvent", "RightButtonPressEvent"):
            tags.append(iren.AddObserver(ev, self._tip_suspend, 0.5))
        for ev in ("LeftButtonReleaseEvent", "MiddleButtonReleaseEvent", "RightButtonReleaseEvent", "LeaveEvent"):
            tags.append(iren.AddObserver(ev, self._tip_resume, 0.5))
        for tag in tags:
            iren.GetCommand(tag).SetPassiveObserver(True)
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
        # G-code preview: toolpaths from OrcaSlicer, a layer slider on the right, a legend bottom-left
        self._tp: gcode.Toolpaths | None = None
        self._tp_actor = None
        self._tp_hidden: set[str] = set()
        self._tp_layer = 0
        self.layer_slider = LayerSlider(self)
        self.layer_slider.hide()
        self.layer_slider.layerChanged.connect(self._on_layer)
        self.legend = Legend(self)
        self.legend.hide()
        self.legend.featureToggled.connect(self._on_feature_toggled)
        # Export STEP, bottom right (Paul, 24/10/2026): the solid as it stands, fixes and orientation included.
        # Shown for STEP models only, and it steps aside while the Scan and fix card has that corner.
        self.btn_export = QPushButton("Export STEP", self)
        self.btn_export.setIcon(_save_icon())
        self.btn_export.setToolTip("Save the model as it stands, with any fixes applied and the orientation as shown, "
                                   "to a STEP file (Ctrl+S).")
        self.btn_export.clicked.connect(self.exportStepRequested.emit)
        self.btn_export.hide()
        self._exportable = False
        # Compare (Paul, 11/12/2026): the original against the fixed model. The button sits left of Export STEP
        # once a fix has changed the model; the panel bottom-left flips between the two while it is on.
        self.btn_compare = QPushButton("Compare", self)
        self.btn_compare.setObjectName("Secondary")
        self.btn_compare.setToolTip("See what the fixes changed: the original against the model as it stands (C).")
        self.btn_compare.clicked.connect(self.compareRequested.emit)
        self.btn_compare.hide()
        self._comparable = False
        self._cmp_actors: list = []
        from layerwise.ui.compare_bar import CompareBar
        self.compare_bar = CompareBar(self)
        self.compare_bar.hide()
        self.compare_bar.modeChanged.connect(self.compareModeChanged.emit)
        self.compare_bar.layoutChanged.connect(self.compareLayoutChanged.emit)
        self.compare_bar.optionsChanged.connect(self.compareOptionsChanged.emit)
        self.compare_bar.stepRequested.connect(self.compareStep.emit)
        self.compare_bar.closeRequested.connect(self.compareClosed.emit)
        # side by side: a second renderer over the right half, on the main one's camera, with a name over each half
        self._cmp_right: vtkRenderer | None = None
        self._cmp_split_on = False
        self._cmp_edges: dict[int, tuple] = {}
        self._cmp_labels = [QLabel("Original", self), QLabel("Fixed", self)]
        self._cmp_divider = QFrame(self)
        for w in (*self._cmp_labels, self._cmp_divider):
            w.hide()
        self._style_compare_labels()
        # Scan and fix: the candidate solid drawn over the ghosted model, the card bottom-right, the camera flight
        self._cand_actor = None
        self.fix_card = None
        self._fly_timer = QTimer(self)
        self._fly_timer.setInterval(16)
        self._fly_timer.timeout.connect(self._fly_step)
        self._fly: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int] | None = None

    # ---- model ------------------------------------------------------------------------
    def set_model(self, model: LoadedModel | None, profile: PrinterProfile, keep_camera: bool = False) -> None:
        """Show a model. `keep_camera` leaves the view where it is (Scan and fix swapping in an edited solid)."""
        self._profile = profile
        self.set_mode(None)
        self._model = model
        self.clear_highlight()
        self.clear_candidate()
        self.clear_toolpaths()
        self.clear_compare(render=False)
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
        if keep_camera:
            self.plotter.render()
        else:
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

    # ---- hover tip ------------------------------------------------------------------------
    def set_results(self, results: dict[str, RuleResult], titles: dict[str, str]) -> None:
        """Results to look up under the cursor; per rule, which finding (index) owns each triangle."""
        self._results = results
        self._titles = titles
        self._owners = {}
        n = len(self._poly.faces) // 4 if self._poly is not None else 0
        for rid, r in results.items():
            if r.categories is None or not r.findings:
                continue
            owner = np.full(n, -1, dtype=np.int64)
            for i, f in enumerate(r.findings):
                if f.triangles is not None and len(f.triangles):
                    tris = np.asarray(f.triangles, dtype=np.int64)
                    tris = tris[(tris >= 0) & (tris < n)]
                    owner[tris] = np.where(owner[tris] < 0, i, owner[tris])
            self._owners[rid] = owner
        self._hide_tip()

    def _tip_suspend(self, *_args) -> None:
        self._tip_suspended = True
        self._hide_tip()

    def _tip_resume(self, obj, event) -> None:
        self._tip_suspended = False
        if event == "LeaveEvent":
            self._hide_tip()

    def _tip_move(self, *_args) -> None:
        if self._tip_suspended or self._model_actor is None or not self._results or self._cmp_actors:
            return
        x, y = self.plotter.iren.interactor.GetEventPosition()
        now = time.perf_counter()
        if abs(x - self._tip_last[0]) < 2 and abs(y - self._tip_last[1]) < 2:
            return
        if now - self._tip_time < 0.03:
            return
        self._tip_last, self._tip_time = (x, y), now
        self._tip_picker.InitializePickList()
        self._tip_picker.AddPickList(self._model_actor)
        face = self._tip_picker.GetCellId() if self._tip_picker.Pick(x, y, 0, self.plotter.renderer) else -1
        # VTK counts y from the bottom of the render window in device pixels; Qt from the top of the widget in
        # logical pixels (the two differ by the screen's pixel ratio, which View > UI size also feeds)
        ratio = float(self.plotter.interactor.devicePixelRatioF() or 1.0)
        qx, qy = int(x / ratio), int(self.plotter.interactor.height() - y / ratio)
        if face < 0:
            self._hide_tip()
            return
        if face == self._tip_face and self._tip.isVisible():
            self._tip.place(qx, qy)
            return
        entries = self._tip_entries(int(face))
        self._tip_face = int(face)
        if not entries:
            self._hide_tip()
            return
        self._tip.set_entries(entries)
        self._tip.place(qx, qy)

    def _tip_entries(self, face: int) -> list[tuple[str, str, int, str]]:
        """(rule id, title, severity, finding title) for every check that struggles or fails on this face."""
        out = []
        for rid in sorted(self._results):
            r = self._results[rid]
            if r.categories is None or face >= len(r.categories):
                continue
            sev = int(r.categories[face])
            if sev < int(Severity.WARN) and sev != int(Severity.SUPPORT):
                continue
            finding = ""
            owner = self._owners.get(rid)
            if owner is not None and 0 <= owner[face] < len(r.findings):
                finding = r.findings[int(owner[face])].title
            out.append((rid, self._titles.get(rid, ""), sev, finding))
        return out

    def _hide_tip(self) -> None:
        self._tip_face = -1
        if self._tip.isVisible():
            self._tip.hide()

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
        if self._tp is not None:           # a recolour re-adds the actor: keep it ghosted under the toolpaths
            prop.SetOpacity(0.12)
            self._model_actor.SetPickable(False)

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
    def _make_overlay(self) -> vtkRenderer:
        """A second renderer layer over the main one: the same camera, its own depth buffer, so whatever is drawn
        here shows through the model and through the Scan and fix preview. Paul, 08/12/2026: in the dark theme the
        outline of the current lip was drawn in the preview's own colour, under the preview's wedge, and nothing on
        screen marked which lip the wizard was on once he had orbited away."""
        win = self.plotter.render_window
        ov = vtkRenderer()
        ov.SetLayer(1)
        ov.InteractiveOff()
        ov.SetActiveCamera(self.plotter.renderer.GetActiveCamera())
        win.SetNumberOfLayers(2)
        win.AddRenderer(ov)
        return ov

    def _overlay_actor(self, data, rgb, opacity: float = 1.0, wire: bool = False, width: float = 1.0,
                       tubes: bool = False) -> vtkActor:
        mapper = vtkPolyDataMapper()
        mapper.SetInputData(data)
        mapper.ScalarVisibilityOff()
        actor = vtkActor()
        actor.SetMapper(mapper)
        p = actor.GetProperty()
        p.SetColor(*rgb)
        p.SetOpacity(opacity)
        p.LightingOff()
        p.SetLineWidth(width)
        if wire:
            p.SetRepresentationToWireframe()
        if tubes:
            p.SetRenderLinesAsTubes(True)
        actor.SetPickable(False)
        self._overlay.AddActor(actor)
        return actor

    def highlight(self, triangles: np.ndarray | None, centroid: np.ndarray | None = None,
                  lines: np.ndarray | None = None, severity: Severity | int | None = None,
                  accent: np.ndarray | None = None) -> None:
        """Mark a finding: its faces tinted in the finding's own colour and outlined, plus any extra lines, all on
        the overlay layer so they read through the model and the preview from any angle. `accent` lines are drawn
        in amber: the outline of material a fix adds, which the preview's one colour cannot show against a wall
        behind it."""
        self.clear_highlight()
        if self._poly is None:
            return
        self._overlay.SetActiveCamera(self.plotter.renderer.GetActiveCamera())
        sev = int(severity) if severity is not None else int(Severity.FAIL)
        tint = SEVERITY_RGB.get(sev, SEVERITY_RGB[int(Severity.FAIL)])
        outline = brand.hex_to_rgb01(brand.HIGHLIGHT)
        if triangles is not None and len(triangles) > 0:
            surf = self._poly.extract_cells(np.asarray(triangles, dtype=np.int64)).extract_surface()
            self._glow_actor = self._overlay_actor(surf, tint, opacity=0.4)
            self._highlight_actor = self._overlay_actor(surf, outline, wire=True, width=3)
        if lines is not None and len(lines) > 0:
            pts = np.asarray(lines, dtype=float).reshape(-1, 3)
            self._lines_actor = self._overlay_actor(pv.line_segments_from_points(pts), outline, width=4, tubes=True)
        if accent is not None and len(accent) > 0:
            pts = np.asarray(accent, dtype=float).reshape(-1, 3)
            self._accent_actor = self._overlay_actor(pv.line_segments_from_points(pts), brand.hex_to_rgb01(brand.WARN),
                                                     width=4, tubes=True)
        if centroid is not None:
            self.fly_to(centroid)
        self.plotter.render()

    def clear_highlight(self) -> None:
        for attr in ("_highlight_actor", "_glow_actor", "_lines_actor", "_accent_actor"):
            a = getattr(self, attr)
            if a is not None:
                self._overlay.RemoveActor(a)
                setattr(self, attr, None)

    def fly_to(self, point: np.ndarray) -> None:
        cam = self.plotter.camera
        pos = np.asarray(cam.position)
        focal = np.asarray(cam.focal_point)
        offset = pos - focal
        cam.focal_point = tuple(point)
        cam.position = tuple(point + offset)
        self.plotter.render()

    def focus_on(self, triangles: np.ndarray | None, centroid: np.ndarray | None,
                 lines: np.ndarray | None = None, direction=None, radius: float | None = None,
                 severity: Severity | int | None = None, exact: bool = False) -> None:
        """Scan and fix: outline the finding and fly the camera to frame it (a short animated move that brings
        the finding to about a third of the view). `direction` is where the camera should sit relative to the
        finding (a vector from it towards the camera); None keeps the current viewing direction. `exact` takes the
        direction as given (the caller has checked the line of sight) instead of whichever end is nearer the camera."""
        self.highlight(triangles, None, lines, severity=severity)
        if self._poly is None or centroid is None or self._model is None:
            return
        centroid = np.asarray(centroid, dtype=float)
        if radius is None:
            radius = 3.0
            if triangles is not None and len(triangles):
                vids = np.unique(self._model.mesh.faces[np.asarray(triangles, dtype=np.int64)])
                pts = self._model.mesh.vertices[vids]
                radius = max(radius, float(np.linalg.norm(pts - centroid, axis=1).max()))
            if lines is not None and len(lines):
                pts = np.asarray(lines, dtype=float).reshape(-1, 3)
                radius = max(radius, float(np.linalg.norm(pts - centroid, axis=1).max()))
        radius = max(float(radius), 3.0)
        cam = self.plotter.camera
        pos0 = np.asarray(cam.position, dtype=float)
        foc0 = np.asarray(cam.focal_point, dtype=float)
        current = pos0 - foc0
        current /= max(float(np.linalg.norm(current)), 1e-9)
        if direction is None:
            direction = current
        else:
            direction = np.asarray(direction, dtype=float)
            direction /= max(float(np.linalg.norm(direction)), 1e-9)
            if not exact and float(direction @ current) < 0 and abs(float(direction[2])) < 0.5:
                direction = -direction            # whichever end of the axis is nearer the camera
                direction[2] = abs(direction[2])
        half = np.radians(float(cam.view_angle) / 2.0)
        distance = radius / np.tan(half) * 1.8
        if self._bounds is not None:
            diag = float(np.linalg.norm(self._bounds[1] - self._bounds[0]))
            distance = min(max(distance, 2.5 * radius), 2.0 * diag)
        pos1 = centroid + direction * distance
        self._fly = (pos0, foc0, pos1, centroid, 0)
        self._fly_timer.start()

    def _fly_step(self) -> None:
        if self._fly is None:
            self._fly_timer.stop()
            return
        pos0, foc0, pos1, foc1, i = self._fly
        n = 18
        i += 1
        t = i / n
        s = t * t * (3 - 2 * t)                       # ease in and out
        cam = self.plotter.camera
        cam.focal_point = tuple(foc0 + (foc1 - foc0) * s)
        cam.position = tuple(pos0 + (pos1 - pos0) * s)
        cam.up = (0, 0, 1)
        self.plotter.render()
        if i >= n:
            self._fly = None
            self._fly_timer.stop()
        else:
            self._fly = (pos0, foc0, pos1, foc1, i)

    # ---- Scan and fix: the candidate solid over the ghosted original ------------------------
    def show_candidate(self, mesh) -> None:
        """Draw an edited solid at full strength over the faint original, so the change reads at a glance."""
        self.clear_candidate()
        if mesh is None or self._model_actor is None:
            return
        faces = np.hstack([np.full((len(mesh.faces), 1), 3), mesh.faces]).astype(np.int64)
        poly = pv.PolyData(np.asarray(mesh.vertices, dtype=np.float64), faces)
        self._cand_actor = self.plotter.add_mesh(
            poly, color=brand.SKY, smooth_shading=False, show_edges=False,
            specular=0.25, specular_power=20, ambient=0.3, diffuse=0.8, name="candidate")
        self._cand_actor.SetPickable(False)
        self._ghost(True)
        if self._highlight_actor is not None:
            self._highlight_actor.SetVisibility(True)
        self.plotter.render()

    def clear_candidate(self) -> None:
        if self._cand_actor is not None:
            self.plotter.remove_actor(self._cand_actor, render=False)
            self._cand_actor = None
            if self._tp_actor is None:
                self._ghost(False)
            self.plotter.render()

    # ---- Compare: the original against the model as it stands ---------------------------------
    @property
    def comparing(self) -> bool:
        return bool(self._cmp_actors)

    def set_comparable(self, on: bool) -> None:
        """Show the Compare button (a fix has changed the model)."""
        self._comparable = on
        self._place_overlays()

    def show_compare(self, mode: str, original, now, diff, summary: str, layout: str = "overlay",
                     opts: dict | None = None) -> None:
        """Draw the comparison in place of the checked model (0.6.15; ui/compare_bar.py has where it comes from).

        layout "overlay": one model drawn solid in grey with its changed faces in a hard colour, and the other
        model's changed faces over it, half transparent. mode "fixed" draws the model as it stands (what the
        fixes added in green, what they took away in red over it), mode "original" the part as it was opened
        (what they took away in red, what they add in green over it). layout "side": the original on the left
        with what was taken away in red, the fixed model on the right with what was added in green, on one camera.

        opts: "added" / "removed" (False hides that colour), "xray" (everything unchanged drawn faint, so a
        change behind a wall shows), "wire" (the other model's edges drawn over the solid one).

        The half-transparent faces are drawn pushed a hair back in depth: where they lie on the solid model (a
        wall that was only re-meshed) or inside it (the wall a wedge now covers) the solid one hides them, so only
        what really stands clear of the other model shows."""
        from layerwise.ui.compare_bar import ADDED, REMOVED
        opts = {"added": True, "removed": True, "xray": False, "wire": False, **(opts or {})}
        self._drop_compare_actors()
        if self._model_actor is None:
            return
        self.clear_highlight()
        self._hide_tip()
        side = layout == "side"
        self._split(side)
        main = self.plotter.renderer
        none = np.zeros(0, dtype=np.int64)
        added = np.asarray(diff.added, dtype=np.int64) if opts["added"] else none
        removed = np.asarray(diff.removed, dtype=np.int64) if opts["removed"] else none
        grey = np.asarray(brand.hex_to_rgb01(brand.NEUTRAL))

        def solid(ren, mesh, tint, colour) -> None:
            n = len(mesh.faces)
            if opts["xray"]:
                keep = np.ones(n, dtype=bool)
                keep[tint] = False
                self._cmp_actor(ren, self._cmp_poly(mesh, np.flatnonzero(keep)), brand.NEUTRAL, opacity=0.16)
                if len(tint):
                    self._cmp_actor(ren, self._cmp_poly(mesh, tint), colour)
                return
            poly = self._cmp_poly(mesh)
            rgb = np.tile((grey * 255).astype(np.uint8), (n, 1))
            if len(tint):
                rgb[tint] = (np.asarray(brand.hex_to_rgb01(colour)) * 255).astype(np.uint8)
            poly.cell_data["rgb"] = rgb
            self._cmp_actor(ren, poly, None)

        def over(ren, mesh, tris, colour) -> None:
            if len(tris):
                self._cmp_actor(ren, self._cmp_poly(mesh, tris), colour, opacity=0.55, offset=True)

        if side:
            solid(main, original, removed, REMOVED)
            solid(self._cmp_right, now, added, ADDED)
        elif mode == "fixed":
            solid(main, now, added, ADDED)
            over(main, original, removed, REMOVED)
        else:
            solid(main, original, removed, REMOVED)
            over(main, now, added, ADDED)
        if opts["wire"] and not side:
            self._cmp_actor(main, self._cmp_wire(original if mode == "fixed" else now, (original, now)),
                            brand.HEADING, lines=True)
        self._model_actor.SetVisibility(False)
        self.compare_bar.set_state(mode, summary, layout)
        self.compare_bar.show()
        self.compare_bar.raise_()
        self._place_overlays()
        self.plotter.render()

    @staticmethod
    def _cmp_poly(mesh, tris=None) -> pv.PolyData:
        f = np.asarray(mesh.faces if tris is None else mesh.faces[np.asarray(tris, dtype=np.int64)])
        cells = np.hstack([np.full((len(f), 1), 3), f]).astype(np.int64)
        return pv.PolyData(np.asarray(mesh.vertices, dtype=np.float64), cells)

    def _cmp_wire(self, mesh, keep: tuple) -> pv.PolyData:
        """The mesh's edges as lines (where its surface turns 30 degrees or more), worked out once per mesh."""
        ids = {id(m) for m in keep}
        self._cmp_edges = {k: v for k, v in self._cmp_edges.items() if k in ids}
        if id(mesh) not in self._cmp_edges:
            edges = self._cmp_poly(mesh).extract_feature_edges(feature_angle=30.0, boundary_edges=True,
                                                               non_manifold_edges=False, manifold_edges=False)
            self._cmp_edges[id(mesh)] = (mesh, edges)
        return self._cmp_edges[id(mesh)][1]

    def _cmp_actor(self, ren, poly, colour: str | None, opacity: float = 1.0, lines: bool = False,
                   offset: bool = False) -> None:
        """One actor of the comparison, in the main renderer or the right-hand one. `colour` None: the faces'
        own colours (cell data "rgb")."""
        mapper = vtkPolyDataMapper()
        mapper.SetInputData(poly)
        if colour is None:
            mapper.SetScalarModeToUseCellFieldData()
            mapper.SelectColorArray("rgb")
            mapper.SetColorModeToDirectScalars()
            mapper.ScalarVisibilityOn()
        else:
            mapper.ScalarVisibilityOff()
        if offset:
            mapper.SetResolveCoincidentTopologyToPolygonOffset()
            mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(0.0, 8.0)
        actor = vtkActor()
        actor.SetMapper(mapper)
        p = actor.GetProperty()
        if colour is not None:
            p.SetColor(*brand.hex_to_rgb01(colour))
        p.SetOpacity(opacity)
        if lines:
            p.LightingOff()
            p.SetLineWidth(1.5)
        else:
            p.SetInterpolationToFlat()
            p.SetAmbient(0.3)
            p.SetDiffuse(0.8)
            p.SetSpecular(0.2)
            p.SetSpecularPower(20)
        actor.SetPickable(False)
        ren.AddActor(actor)
        self._cmp_actors.append((ren, actor))

    def _drop_compare_actors(self) -> None:
        for ren, a in self._cmp_actors:
            ren.RemoveActor(a)
        self._cmp_actors = []

    def _split(self, on: bool) -> None:
        """Side by side: the main renderer takes the left half and a second one, on the same camera and the same
        lights, the right half. A drag in either half turns both: the right one takes no events itself, so they
        go to the main one, whose camera it shares."""
        win = self.plotter.render_window
        main = self.plotter.renderer
        self._cmp_split_on = on
        if not on:
            main.SetViewport(0.0, 0.0, 1.0, 1.0)
            if self._cmp_right is not None:
                self._cmp_right.RemoveAllViewProps()
                if win.HasRenderer(self._cmp_right):
                    win.RemoveRenderer(self._cmp_right)
            return
        if self._cmp_right is None:
            r = vtkRenderer()
            r.SetLayer(0)
            r.InteractiveOff()
            lights = main.GetLights()
            if lights.GetNumberOfItems():
                r.AutomaticLightCreationOff()
                lights.InitTraversal()
                for _ in range(lights.GetNumberOfItems()):
                    r.AddLight(lights.GetNextItem())
            self._cmp_right = r
        r = self._cmp_right
        r.SetActiveCamera(main.GetActiveCamera())
        r.SetBackground(*main.GetBackground())
        r.SetBackground2(*main.GetBackground2())
        r.SetGradientBackground(main.GetGradientBackground())
        if not win.HasRenderer(r):
            win.AddRenderer(r)
        main.SetViewport(0.0, 0.0, 0.5, 1.0)
        r.SetViewport(0.5, 0.0, 1.0, 1.0)
        for a in (self._plate_actor, self._plate_grid_actor):
            if a is not None and not r.HasViewProp(a):
                r.AddActor(a)

    def _style_compare_labels(self) -> None:
        for lbl in self._cmp_labels:
            lbl.setStyleSheet(f"background: {brand.PAPER}; color: {brand.HEADING}; border: 1px solid {brand.TRACK}; "
                              "border-radius: 4px; padding: 3px 12px; font-weight: 600;")
        self._cmp_divider.setStyleSheet(f"background: {brand.TRACK};")

    def clear_compare(self, render: bool = True) -> None:
        if not self._cmp_actors and not self._cmp_split_on:
            return
        self._drop_compare_actors()
        self._split(False)
        self.compare_bar.hide()
        if self._model_actor is not None:
            self._model_actor.SetVisibility(True)
        self._place_overlays()
        if render:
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
        """Look at the model from a named view: one of the view cube's sides (top, front, back, left, right),
        "under" (from below, at an angle) or the isometric. Until 0.6.20 Front and Back were each other's view:
        the Front button put the camera behind the part (+Y) while the cube's FRONT is the -Y side, so the
        report's Front and Back pictures carried each other's label too."""
        side = CUBE_SIDES.get(which)
        if side is not None:
            self.plotter.view_vector(side[0], viewup=side[1])
        elif which == "under":
            self.plotter.view_vector((1.0, -1.0, -0.8), viewup=(0.0, 0.0, 1.0))
            self.plotter.camera.up = (0, 0, 1)
        else:
            self.plotter.view_isometric()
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
        self.layer_slider.setStyleSheet(brand.STYLESHEET)
        self.legend.setStyleSheet(brand.STYLESHEET)
        self.compare_bar.apply_theme()
        self._style_compare_labels()
        if self._cmp_right is not None:
            main = self.plotter.renderer
            self._cmp_right.SetBackground(*main.GetBackground())
            self._cmp_right.SetBackground2(*main.GetBackground2())
        self.viewcube.apply_theme()
        if self._tp is not None:
            self._ghost(True)
        self.plotter.render()

    def plate_visible(self, on: bool) -> None:
        """Hide the build plate and its grid (the schematic's captures) and show them again afterwards."""
        for a in (self._plate_actor, self._plate_grid_actor):
            if a is not None:
                a.SetVisibility(on)

    def gizmos_visible(self, on: bool) -> None:
        """Hide the gizmo actors, the view cube and the axes in the corner (report captures) and show them again
        afterwards. A small part framed from a corner brought the axes' Z label into the schematic's isometric."""
        for g in (self._gizmo_rotate, self._gizmo_lay):
            if g.active:
                g.set_visible(on)
        self.viewcube.set_visible(on)
        self._axes.SetVisibility(bool(on))
        if not on:
            self._hide_tip()

    # ---- G-code preview ----------------------------------------------------------------------
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_overlays()

    def _place_overlays(self) -> None:
        w, h = self.width(), self.height()
        top = 180 if w > 700 else 12       # clear the view cube top right
        self.layer_slider.setGeometry(w - self.layer_slider.width() - 12, top, self.layer_slider.width(), max(120, h - top - 12))
        self.legend.adjustSize()
        self.legend.move(12, max(12, h - self.legend.height() - 12))
        if self.fix_card is not None:
            self.fix_card.reposition()
        btn = getattr(self, "btn_export", None)
        if btn is not None:
            btn.adjustSize()
            btn.setVisible(self._exportable and self.fix_card is None)
            btn.move(max(12, w - btn.width() - 12), max(12, h - btn.height() - 12))
            btn.raise_()
        cmp_btn = getattr(self, "btn_compare", None)
        if cmp_btn is not None:
            cmp_btn.adjustSize()
            cmp_btn.setVisible(self._comparable and self.fix_card is None and not self._cmp_actors
                               and self._tp_actor is None)
            x = (btn.x() if btn is not None and btn.isVisible() else w) - cmp_btn.width() - 12
            cmp_btn.move(max(12, x), max(12, h - cmp_btn.height() - 12))
            cmp_btn.raise_()
            bar = self.compare_bar
            bar.adjustSize()
            bar.move(12, max(12, h - bar.height() - 12))
            split = bool(getattr(self, "_cmp_split_on", False))
            for i, lbl in enumerate(getattr(self, "_cmp_labels", [])):
                lbl.setVisible(split)
                lbl.adjustSize()
                lbl.move(int(w * (0.25 + 0.5 * i) - lbl.width() / 2), 12)
                lbl.raise_()
            div = getattr(self, "_cmp_divider", None)
            if div is not None:
                div.setVisible(split)
                div.setGeometry(w // 2 - 1, 0, 2, h)

    def set_exportable(self, on: bool) -> None:
        """Show the Export STEP button (a STEP model is loaded)."""
        self._exportable = on
        self._place_overlays()

    def refresh_overlays(self) -> None:
        """Re-place the floating widgets (the Scan and fix card came or went)."""
        self._place_overlays()

    def show_toolpaths(self, tp: gcode.Toolpaths) -> None:
        """Draw Orca's toolpaths over the model (ghosted), with the slider and legend."""
        self.clear_highlight()
        self._hide_tip()
        self._tp = tp
        self._tp_hidden = set()
        self._tp_layer = tp.n_layers
        lengths = tp.length_by_feature()
        order = [f for f in gcode.FEATURE_ORDER if f in tp.features] + [f for f in tp.features if f not in gcode.FEATURE_ORDER]
        self.legend.set_features([(f, gcode.colour_of(f), lengths.get(f, 0.0)) for f in order if lengths.get(f, 0.0) > 0])
        self.layer_slider.set_layers(tp.layer_z)
        self._ghost(True)
        self._rebuild_toolpaths()
        for wdg in (self.layer_slider, self.legend):
            wdg.setStyleSheet(brand.STYLESHEET)
            wdg.show()
            wdg.raise_()
        self._place_overlays()
        self.plotter.render()

    def clear_toolpaths(self) -> None:
        if self._tp is None and self._tp_actor is None:
            return
        self._tp = None
        if self._tp_actor is not None:
            self.plotter.remove_actor(self._tp_actor, render=False)
            self._tp_actor = None
        self.layer_slider.hide()
        self.legend.hide()
        self._ghost(False)
        self.plotter.render()

    @property
    def previewing(self) -> bool:
        return self._tp is not None

    def toolpaths_visible(self, on: bool) -> None:
        """Hide the toolpaths (report captures of the checks) without leaving the preview."""
        if self._tp_actor is not None:
            self._tp_actor.SetVisibility(on)
        if self._model_actor is not None and self._tp is not None:
            self._model_actor.GetProperty().SetOpacity(0.12 if on else 1.0)

    def _ghost(self, on: bool) -> None:
        """A faint model under the toolpaths, or the normal solid one."""
        if self._model_actor is None:
            return
        prop = self._model_actor.GetProperty()
        if on:
            prop.SetOpacity(0.12)
            self._model_actor.SetPickable(False)
        else:
            prop.SetOpacity(1.0)
            self._model_actor.SetPickable(True)

    def _on_layer(self, n: int) -> None:
        self._tp_layer = n
        if self._tp is not None:
            self._rebuild_toolpaths()
            self.plotter.render()

    def _on_feature_toggled(self, name: str, on: bool) -> None:
        if on:
            self._tp_hidden.discard(name)
        else:
            self._tp_hidden.add(name)
        if self._tp is not None:
            self._rebuild_toolpaths()
            self.plotter.render()

    def _rebuild_toolpaths(self) -> None:
        """One line-segment actor for everything up to the chosen layer, coloured per feature."""
        tp = self._tp
        if tp is None:
            return
        keep = tp.layer < self._tp_layer
        if self._tp_hidden:
            hidden = np.array([f in self._tp_hidden for f in tp.features], dtype=bool)
            keep &= ~hidden[tp.feature]
        if self._tp_actor is not None:
            self.plotter.remove_actor(self._tp_actor, render=False)
            self._tp_actor = None
        n = int(keep.sum())
        if n == 0:
            return
        pts = np.empty((2 * n, 3), dtype=np.float64)
        pts[0::2] = tp.start[keep]
        pts[1::2] = tp.end[keep]
        lines = np.empty((n, 3), dtype=np.int64)
        lines[:, 0] = 2
        lines[:, 1] = np.arange(0, 2 * n, 2)
        lines[:, 2] = lines[:, 1] + 1
        poly = pv.PolyData(pts, lines=lines.ravel())
        palette = np.array([brand.hex_to_rgb01(gcode.colour_of(f)) for f in tp.features], dtype=np.float32)
        poly.cell_data["rgb"] = palette[tp.feature[keep]]
        self._tp_actor = self.plotter.add_mesh(poly, scalars="rgb", rgb=True, line_width=3, lighting=False,
                                               render_lines_as_tubes=True, name="toolpaths")
        self._tp_actor.SetPickable(False)
