"""Main window: side panel on the left, viewport on the right, drag-and-drop, menus."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh.transformations as tf
from PySide6.QtCore import QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QDragEnterEvent, QDropEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMainWindow, QMessageBox, QProgressDialog, QSplitter

from layerwise import APP_NAME, __version__, brand, dimensions, drawing, licence, report, schematic
from layerwise.model import LoadedModel, SUPPORTED_EXTENSIONS, load_model
from layerwise.model.loader import FILE_FILTER
from layerwise.rules import ALL_RULES, Finding, PrinterProfile, RuleResult
from layerwise.rules.base import run_rule
from layerwise.rules.r09_orientation import best_orientation
from layerwise.ui.export_dialog import ExportDialog
from layerwise.ui.fix_wizard import FixWizard
from layerwise.ui.licence_dialog import LicenceDialog
from layerwise.ui.side_panel import SidePanel
from layerwise.slicer import engine
from layerwise.ui.viewport import Viewport


class _SliceWorker(QThread):
    """Runs the slicing engine off the UI thread; the progress box stays live and Cancel just ignores the result."""
    done = Signal(object)
    failed = Signal(str, str)          # message, details (the engine's log for the Show details button)

    def __init__(self, exe, mesh, profile, settings, parent=None) -> None:
        super().__init__(parent)
        self._args = (exe, mesh, profile, settings)

    def run(self) -> None:
        try:
            self.done.emit(engine.slice_mesh(*self._args))
        except Exception as exc:      # reported in a box, never a crash
            self.failed.emit(str(exc), getattr(exc, "details", ""))


class MainWindow(QMainWindow):
    modelTransformed = Signal()       # a rotation or orientation was applied (the tutorial listens)
    wizardStarted = Signal()          # Scan and Fix opened
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1400, 860)
        self.setMinimumSize(940, 660)                # below this the panel's two panes and the view crush each other
        self.setAcceptDrops(True)
        self.settings = QSettings("CDG 3D TECH", APP_NAME)

        self.model: LoadedModel | None = None
        self.results: dict[str, RuleResult] = {}
        self.combined: RuleResult | None = None      # worst result of every check per face
        self.cum_rotation = np.eye(3)                # rotation applied since the file was loaded
        self._running_rules = False
        self.checks_held = False                     # "Position the part first": no check runs until Run DfAM Simulation Check
        self._rules = {r.id: r for r in ALL_RULES}

        self.panel = SidePanel()
        self.viewport = Viewport()
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self.panel)
        split.addWidget(self.viewport)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([400, 1000])
        self.setCentralWidget(split)

        self.panel.openRequested.connect(self.open_dialog)
        self.panel.profileChanged.connect(self._on_profile)
        self.panel.ruleToggled.connect(lambda _rid, _on: self._rerun())
        self.panel.activeRuleChanged.connect(self._on_active_rule)
        self.panel.findingSelected.connect(self._on_finding)
        self.panel.applyOrientation.connect(self._apply_orientation)
        self.panel.viewRequested.connect(self.viewport.view_from)
        self.panel.themeToggled.connect(self.toggle_theme)
        self.panel.runRequested.connect(self.run_simulation)
        self.panel.exportRequested.connect(self.export_dialog)
        self.panel.schematicRequested.connect(lambda: self.export_schematic())
        self.panel.downloadRequested.connect(lambda fmt: self.export_model(fmt))
        self.panel.wireframeToggled.connect(self._on_wireframe)
        self.panel.rotateRequested.connect(self._rotate_step)
        self.panel.modeChanged.connect(self._on_mode)
        self.panel.previewRequested.connect(self.preview_gcode)
        self.panel.previewSettingsChanged.connect(self._save_preview_settings)
        self.panel.scanFixRequested.connect(self.scan_and_fix)
        self.wizard: FixWizard | None = None
        self.tour = None                             # the running tutorial tour (ui/tutorial.py)
        self._fix_engine = None                      # the worker process behind Scan and Fix, started on first use
        self._original = None                        # the mesh as opened, kept from the first fix on (Compare)
        self._diff = None                            # compare.Diff of it against the model as it stands
        self._compare_mode = "fixed"
        self._compare_layout = "overlay"             # or "side": the original and the fixed model next to each other
        self._places = None                          # the places the fixes changed (compare.places), for the stepper
        self._place = -1
        self.viewport.compareRequested.connect(lambda: self.compare(True))
        self.viewport.compareModeChanged.connect(lambda mode: self.compare(True, mode))
        self.viewport.compareLayoutChanged.connect(lambda layout: self.compare(True, layout=layout))
        self.viewport.compareOptionsChanged.connect(lambda: self.compare(True) if self.viewport.comparing else None)
        self.viewport.compareStep.connect(self.compare_step)
        self.viewport.compareClosed.connect(lambda: self.compare(False))
        self.viewport.legend.closeRequested.connect(self.exit_preview)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self._escape)
        self._preview_cache: dict[str, engine.SliceResult] = {}
        self._preview_worker: _SliceWorker | None = None
        self._preview_result: engine.SliceResult | None = None
        self.panel.set_preview_settings(self._load_preview_settings())
        self.panel.autoOrientRequested.connect(self._auto_orient)
        self.panel.resetOrientationRequested.connect(self._reset_orientation)
        self.viewport.modelRotated.connect(self._on_model_rotated)
        self.viewport.rotationPreview.connect(self._on_rotation_preview)
        self.viewport.exportStepRequested.connect(lambda: self.export_step())
        tp = self.viewport.transform_panel
        tp.rotateRelative.connect(self._rotate_step)
        tp.rotateAbsolute.connect(self._rotate_absolute)
        tp.resetAbsolute.connect(self._rotate_to_loaded)
        tp.done.connect(self._finish_rotate)

        self._build_menu()
        self.statusBar().showMessage("Ready. Open a model to start.")

        # Debounce profile edits so typing a bed size does not re-run on every keystroke
        self._rerun_timer = QTimer(self)
        self._rerun_timer.setSingleShot(True)
        self._rerun_timer.setInterval(150)
        self._rerun_timer.timeout.connect(self._run_rules)

        self.viewport.set_plate(self.panel.profile())

    # ---- menu --------------------------------------------------------------------------------
    def _build_menu(self) -> None:
        m = self.menuBar().addMenu("&File")
        a = QAction("&Open model...", self)
        a.setShortcut(QKeySequence.StandardKey.Open)
        a.triggered.connect(self.open_dialog)
        m.addAction(a)
        a = QAction("Import &Sample Part", self)
        a.setToolTip("Opens one of the seven sample parts, a different one each time, to try the checks and fixes on.")
        a.triggered.connect(self.import_sample_part)
        m.addAction(a)
        a = QAction("&Reload", self)
        a.setShortcut(QKeySequence("F5"))
        a.triggered.connect(lambda: self.open_path(self.model.path, checks="keep") if self.model else None)
        m.addAction(a)
        m.addSeparator()
        self.act_fix = QAction("Scan and &fix...", self)
        self.act_fix.setShortcut(QKeySequence("Ctrl+F"))
        self.act_fix.setToolTip("Walk through every flagged hole and cut a fix into the model. STEP files only.")
        self.act_fix.setEnabled(False)
        self.act_fix.triggered.connect(self.scan_and_fix)
        m.addAction(self.act_fix)
        m.addSeparator()
        a = QAction("Save &screenshot...", self)
        a.triggered.connect(self._screenshot)
        m.addAction(a)
        a = QAction("DfAM &Overview Document...", self)
        a.setShortcut(QKeySequence("Ctrl+E"))
        a.setToolTip("The report: choose PDF or HTML and where to save it.")
        a.triggered.connect(lambda: self.export_dialog())
        m.addAction(a)
        a = QAction("DfAM Overview Document (&HTML)...", self)
        a.setToolTip("Write a self-contained HTML report with the findings, two views of the model and a 3D view "
                     "to turn in the browser.")
        a.triggered.connect(lambda: self.export_report())
        m.addAction(a)
        a = QAction("DfAM Overview Document (&PDF)...", self)
        a.setShortcut(QKeySequence("Ctrl+P"))
        a.setToolTip("Write a PDF report: six views of the part next to what passes and what fails.")
        a.triggered.connect(lambda: self.export_pdf())
        m.addAction(a)
        a = QAction("Create Schematics P&DF...", self)
        a.setShortcut(QKeySequence("Ctrl+D"))
        a.setToolTip("A one-page drawing sheet: top, front, right and isometric views with overall dimensions.")
        a.triggered.connect(lambda: self.export_schematic())
        m.addAction(a)
        # Paul's names (18/12/2026): "Export Model As.." for what was "Download model as", and no "Export STEP..." of
        # its own in this menu, since the STEP entry here is the same thing. Ctrl+S, which that item had, is on it.
        dl = m.addMenu("&Export Model As..")
        self.act_download: dict[str, QAction] = {}
        for fmt, label in (("step", "STEP..."), ("stl", "STL..."), ("obj", "OBJ..."), ("3mf", "3MF...")):
            a = QAction(label, self)
            a.setToolTip("The model as it sits, orientation and fixes included.")
            if fmt == "step":
                a.setShortcut(QKeySequence("Ctrl+S"))
            a.triggered.connect(lambda _c=False, f=fmt: self.export_model(f))
            dl.addAction(a)
            self.act_download[fmt] = a
        self.act_download["step"].setEnabled(False)
        m.addSeparator()
        a = QAction("E&xit", self)
        a.setShortcut(QKeySequence.StandardKey.Quit)
        a.triggered.connect(self.close)
        m.addAction(a)

        v = self.menuBar().addMenu("&View")
        for label, key, sc in (("Isometric", "iso", "1"), ("Top", "top", "2"), ("Front", "front", "3"),
                               ("Right", "right", "4"), ("From below", "under", "5"), ("Back", "back", "6"),
                               ("Left", "left", "7")):
            a = QAction(label, self)
            a.setShortcut(QKeySequence(sc))
            a.triggered.connect(lambda _c, k=key: self.viewport.view_from(k))
            v.addAction(a)
        v.addSeparator()
        self.act_compare = QAction("&Compare with the original", self)
        self.act_compare.setCheckable(True)
        self.act_compare.setShortcut(QKeySequence("C"))
        self.act_compare.setToolTip("See what the fixes changed: the original against the model as it stands. "
                                    "O flips between the two while it is on.")
        self.act_compare.setEnabled(False)
        self.act_compare.triggered.connect(lambda on: self.compare(on))
        v.addAction(self.act_compare)
        a = QAction("Compare: flip &Original / Fixed", self)
        a.setShortcut(QKeySequence("O"))
        a.triggered.connect(lambda: self.compare(True, "fixed" if self._compare_mode == "original" else "original")
                            if self.viewport.comparing else None)
        v.addAction(a)
        a = QAction("Compare: &side by side / overlay", self)
        a.setShortcut(QKeySequence("S"))
        a.triggered.connect(lambda: self.compare(True, layout="overlay" if self._compare_layout == "side" else "side")
                            if self.viewport.comparing else None)
        v.addAction(a)
        for text, key, step in (("Compare: &next change", "N", 1), ("Compare: &previous change", "P", -1)):
            a = QAction(text, self)
            a.setShortcut(QKeySequence(key))
            a.triggered.connect(lambda _c=False, s=step: self.compare_step(s))
            v.addAction(a)
        v.addSeparator()
        a = QAction("Reset camera", self)
        a.setShortcut(QKeySequence("Home"))
        a.triggered.connect(self.viewport.reset_camera)
        v.addAction(a)
        v.addSeparator()
        # UI size: one radio item per scale; the choice is saved and the app restarts to apply it
        from layerwise.app import UI_SCALES, ui_scale
        from PySide6.QtGui import QActionGroup
        size_menu = v.addMenu("&UI size")
        self._ui_scale_group = QActionGroup(self)
        self._ui_scale_group.setExclusive(True)
        current = ui_scale()
        for s in UI_SCALES:
            a = QAction(f"{s * 100:.0f}%" + ("  (default)" if s == 1.0 else ""), self)
            a.setCheckable(True)
            a.setChecked(abs(s - current) < 1e-6)
            a.setData(s)
            a.triggered.connect(lambda _c, s=s: self._set_ui_scale(s))
            self._ui_scale_group.addAction(a)
            size_menu.addAction(a)

        o = self.menuBar().addMenu("&Orientation")
        self.act_rotate = QAction("&Rotate with the rings", self)
        self.act_rotate.setCheckable(True)
        self.act_rotate.setShortcut(QKeySequence("R"))
        self.act_rotate.toggled.connect(lambda on: self.panel.set_mode("rotate" if on else ""))
        o.addAction(self.act_rotate)
        self.act_lay = QAction("Lay on &face", self)
        self.act_lay.setCheckable(True)
        self.act_lay.setShortcut(QKeySequence("F"))
        self.act_lay.toggled.connect(lambda on: self.panel.set_mode("lay" if on else ""))
        o.addAction(self.act_lay)
        a = QAction("&Auto-orient for printing", self)
        a.setShortcut(QKeySequence("Ctrl+R"))
        a.triggered.connect(self._auto_orient)
        o.addAction(a)
        a = QAction("Reset to as &loaded", self)
        a.triggered.connect(self._reset_orientation)
        o.addAction(a)
        o.addSeparator()
        self.act_wire = QAction("&Wireframe", self)
        self.act_wire.setCheckable(True)
        self.act_wire.setShortcut(QKeySequence("W"))
        self.act_wire.toggled.connect(self.panel.chk_wireframe.setChecked)
        o.addAction(self.act_wire)
        a = QAction("Run &simulation", self)
        a.setShortcut(QKeySequence("F6"))
        a.triggered.connect(self.run_simulation)
        o.addAction(a)
        a = QAction("Preview &G-code", self)
        a.setShortcut(QKeySequence("F7"))
        a.setToolTip("Slice the part at the Print preview settings and draw the toolpaths.")
        a.triggered.connect(self.preview_gcode)
        o.addAction(a)

        h = self.menuBar().addMenu("&Help")
        a = QAction("Start the &tutorial", self)
        a.triggered.connect(lambda: self.start_tutorial("window"))
        h.addAction(a)
        a = QAction("&Fix a part (tutorial)", self)
        a.triggered.connect(lambda: self.start_tutorial("fix"))
        h.addAction(a)
        h.addSeparator()
        a = QAction("&Licence...", self)
        a.triggered.connect(lambda: self.show_licence())
        h.addAction(a)
        # DEMO MODE (temporary, Paul 10/12/2026, for showing the software to the team): see restart_demo
        a = QAction("&Demo: restart as a first-time user", self)
        a.setToolTip("Closes LayerWise and starts it again the way a new PC sees it: the licence box with the trial "
                     "offer, the style choice and the welcome card. Your licence and settings are not changed.")
        a.triggered.connect(self.restart_demo)
        h.addAction(a)
        a = QAction("&About LayerWise", self)
        a.triggered.connect(self._about)
        h.addAction(a)

    # ---- loading -------------------------------------------------------------------------------
    def open_dialog(self) -> None:
        start = self.settings.value("last_dir", str(Path.home()))
        path, _ = QFileDialog.getOpenFileName(self, "Open model", start, FILE_FILTER)
        if path:
            self.open_path(path)

    def open_path(self, path: str | Path, checks: str = "ask") -> None:
        """Load a file. `checks`: "ask" puts the question (run the DfAM checks now, or position the part first and
        run them from the button; Paul, 09/12/2026: a big part rotates slowly while every move re-runs them),
        "now" runs them straight away (the sample part, the command line), "keep" keeps the current hold (Reset)."""
        path = Path(path)
        if not self.licence_ok():
            return
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            QMessageBox.warning(self, APP_NAME, f"Unsupported file type: {path.suffix}\nSupported: STEP, STL, OBJ, 3MF")
            return
        self.statusBar().showMessage(f"Loading {path.name}...")
        self.repaint()
        try:
            model = load_model(path, remember=True)
        except Exception as exc:  # show the user, do not crash
            self.statusBar().showMessage("Load failed.")
            QMessageBox.critical(self, APP_NAME, f"Could not load {path.name}:\n\n{exc}")
            return
        self._stop_wizard()
        self.model = model
        self._forget_original()
        self.cum_rotation = np.eye(3)
        self.panel.set_mode("")
        self._sync_transform_panel()
        self.settings.setValue("last_dir", str(path.parent))
        self._licence_banner(licence.status())
        self.panel.set_model_text(model.describe() + ("\n" + "\n".join(model.load_notes) if model.load_notes else ""))
        self.panel.set_fixable(model.shape is not None)
        self.act_fix.setEnabled(model.shape is not None)
        self.act_download["step"].setEnabled(model.shape is not None)
        self.viewport.set_exportable(model.shape is not None)
        self.viewport.set_model(model, self.panel.profile())
        if model.shape is not None:
            QTimer.singleShot(1500, self.warm_engines)        # the fix engines load while the checks are read
        if checks == "ask":
            self.checks_held = not self._ask_run_checks(path)
        elif checks == "now":
            self.checks_held = False
        self.panel.set_held(self.checks_held)
        if self.checks_held:
            self._hold_checks()
        else:
            self._run_rules()

    def _ask_run_checks(self, path: Path) -> bool:
        """Run the DfAM checks now? Yes, or position the part first (True = run now)."""
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"{path.name} is loaded. Run the DfAM checks now?")
        box.setInformativeText("Position the part first and the checks wait until you press Run DfAM Simulation Check, "
                               "so a big part turns without a re-check after every move.")
        btn_now = box.addButton("Yes, run them now", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Position the part first", QMessageBox.ButtonRole.ActionRole)
        box.setDefaultButton(btn_now)
        box.exec()
        return box.clickedButton() is btn_now

    def _hold_checks(self) -> None:
        """No results: the model plain, the dots grey, the findings box and status bar say why."""
        self.results = {}
        self.combined = None
        self.viewport.set_results({}, {r.id: r.title for r in ALL_RULES})
        self.viewport.colour_by(None)
        self.statusBar().showMessage("Checks held: position the part, then press Run DfAM Simulation Check.")

    # ---- Scan and Fix ------------------------------------------------------------------------------
    def scan_and_fix(self) -> None:
        """Start the repair wizard (docs/ROADMAP.md): STEP models only."""
        if self.model is None:
            QMessageBox.information(self, APP_NAME, "Open a model first.")
            return
        if self.model.shape is None:
            QMessageBox.information(self, APP_NAME, "Scan and Fix works on STEP files: the fixes edit the solid's faces, "
                                                    "and a mesh has none to edit.")
            return
        if not self.licence_ok():
            return
        if self.wizard is not None and self.wizard.active:
            return
        if self.viewport.previewing:
            self.exit_preview()
        self.compare(False)
        if self.checks_held:
            self.run_simulation()                    # the wizard queues the findings, so it needs them
        self.panel.set_mode("")
        self.wizard = FixWizard(self)
        self.wizard.closed.connect(self._on_wizard_closed)
        self.wizard.start()
        self.wizardStarted.emit()

    def _on_wizard_closed(self) -> None:
        self.wizard = None
        self._on_active_rule(self.panel.active_rule())

    def _stop_wizard(self) -> None:
        if self.wizard is not None and self.wizard.active:
            self.wizard.stop()

    def fix_engine(self):
        """The fix engine (fix/engine.py): the kernel's work runs in its worker process behind a please-wait box
        so the window never freezes (Paul, 29/10/2026). None if it cannot be made, and the wizard works inline."""
        if self._fix_engine is None:
            try:
                from layerwise.fix.engine import FixEngine
                self._fix_engine = FixEngine()
            except Exception:
                return None
        return self._fix_engine

    def shutdown_fix_engine(self) -> None:
        if self._fix_engine is not None:
            self._fix_engine.shutdown()
            self._fix_engine = None
        if getattr(self, "_ahead", None) is not None:
            self._ahead_timer.stop()
            self._ahead.shutdown()
            self._ahead = None

    def background_engine(self):
        """The engine that works ahead on other cores (fix/engine.py BackgroundEngine), polled from a timer while
        it has anything to do; None when it cannot be had (then nothing is done ahead, and nothing is lost)."""
        if getattr(self, "_ahead", None) is None:
            try:
                from layerwise.fix.engine import BackgroundEngine
                self._ahead = BackgroundEngine()
                self._ahead_timer = QTimer(self)
                self._ahead_timer.setInterval(80)
                self._ahead_timer.timeout.connect(self._poll_ahead)
            except Exception:
                self._ahead = None
                return None
        self._ahead_timer.start()
        return self._ahead

    def _poll_ahead(self) -> None:
        eng = getattr(self, "_ahead", None)
        if eng is None:
            self._ahead_timer.stop()
            return
        eng.poll()
        fix = self._fix_engine
        if fix is not None:
            fix.drain()
        if eng.idle and eng._ready and not (fix is not None and fix.trailing):
            self._ahead_timer.stop()

    def drain_engines(self) -> None:
        """Take in whatever the engines have worked out ahead, now (before an Apply re-runs the checks)."""
        if self._fix_engine is not None:
            self._fix_engine.drain()
        if getattr(self, "_ahead", None) is not None:
            self._ahead.poll()

    def warm_engines(self) -> None:
        """Start the fix engines' processes now, without waiting, so the first preview does not pay for it (a
        couple of seconds each to load the kernel). Called when a STEP model opens."""
        try:
            eng = self.fix_engine()
            if eng is not None:
                eng.spawn()
            ahead = self.background_engine()
            if ahead is not None:
                ahead.spawn()
        except Exception:
            pass

    def replace_model(self, model: LoadedModel, rerun: bool = True) -> None:
        """Swap in an edited solid (Scan and Fix Apply / Undo): same file, same camera, every check re-run
        (`rerun` False during a run of fixes: the caller re-runs them once at the end with `rerun_checks`)."""
        if self._original is None and self.model is not None and model is not self.model:
            # the first change to the part as it was opened: keep its mesh, for Compare and the report
            import trimesh
            self._original = trimesh.Trimesh(np.array(self.model.mesh.vertices, dtype=np.float64),
                                             np.array(self.model.mesh.faces, dtype=np.int64), process=False)
        self._diff = None
        self._places, self._place = None, -1
        self.viewport.clear_compare(render=False)
        self.model = model
        self.viewport.clear_toolpaths()
        self._preview_result = None
        self._preview_cache.clear()
        self.panel.set_model_text(model.describe() + ("\n" + "\n".join(model.load_notes) if model.load_notes else ""))
        self.viewport.set_model(model, self.panel.profile(), keep_camera=True)
        self._sync_compare()
        if rerun:
            self._run_rules()

    # ---- Compare: the original against the model as it stands ----------------------------------------
    def _forget_original(self) -> None:
        self._original = None
        self._diff = None
        self._places, self._place = None, -1
        self._compare_mode = "fixed"
        self.viewport.clear_compare(render=False)
        self._sync_compare()

    def model_changed(self) -> bool:
        """Has a fix changed the model since it was opened? (Undo all the way back makes it the original again.)"""
        o = self._original
        if o is None or self.model is None:
            return False
        now = self.model.mesh
        return len(o.faces) != len(now.faces) or len(o.vertices) != len(now.vertices) \
            or not np.array_equal(o.vertices, now.vertices)

    def _sync_compare(self) -> None:
        on = self.model_changed()
        self.act_compare.setEnabled(on)
        self.act_compare.setChecked(self.viewport.comparing)
        self.viewport.set_comparable(on)

    def model_diff(self):
        """What the fixes changed (compare.Diff), worked out once per model; None when nothing has."""
        if not self.model_changed():
            return None
        if self._diff is None:
            from layerwise import compare
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                self._diff = compare.diff(self._original, self.model.mesh)
            finally:
                QApplication.restoreOverrideCursor()
        return self._diff

    def model_places(self) -> list:
        """The places the fixes changed, each (centre, radius), worked out once per model: the stepper's stops."""
        d = self.model_diff()
        if d is None:
            return []
        if self._places is None:
            from layerwise import compare
            self._places = compare.places(self._original, self.model.mesh, d)
        return self._places

    def compare_step(self, step: int) -> None:
        """Fly to the next (or the previous) place the fixes changed (the arrows on the Compare panel, N and P)."""
        if not self.viewport.comparing:
            return
        places = self.model_places()
        if not places:
            return
        self._place = (self._place + step) % len(places) if self._place >= 0 else (0 if step > 0 else len(places) - 1)
        centre, radius = places[self._place]
        self.viewport.focus_on(None, centre, None, radius=radius)
        self.viewport.compare_bar.set_place(self._place, len(places))
        self.statusBar().showMessage(f"Compare: change {self._place + 1} of {len(places)}.")

    def compare(self, on: bool, mode: str | None = None, layout: str | None = None) -> None:
        """Show the original against the fixed model (View > Compare, the Compare button, C), or go back to the
        checks. `mode` "original" or "fixed" (O flips between them): which one the overlay draws solid. `layout`
        "overlay" or "side" (S): one model with the changes coloured on it, or the two next to each other."""
        if not on:
            if self.viewport.comparing:
                self.viewport.clear_compare()
                self.statusBar().showMessage("Back to the checks.")
            self._sync_compare()
            return
        d = self.model_diff()
        if d is None:
            self._sync_compare()
            return
        if self.wizard is not None and self.wizard.active:
            self._sync_compare()
            return
        if self.viewport.previewing:
            self.exit_preview()
        self.panel.set_mode("")
        self._compare_mode = mode or self._compare_mode
        self._compare_layout = layout or self._compare_layout
        self.viewport.show_compare(self._compare_mode, self._original, self.model.mesh, d, d.summary(),
                                   layout=self._compare_layout, opts=self.viewport.compare_bar.options())
        self.viewport.compare_bar.set_place(self._place, len(self.model_places()))
        self.viewport.refresh_overlays()
        self._sync_compare()
        self.statusBar().showMessage(
            "Compare: the original on the left, the fixed model on the right; added in green, removed in red "
            "(S for the overlay, N and P step through the changes, Esc to leave)." if self._compare_layout == "side" else
            "Compare: the part as it was opened, with what the fixes took away in red (O for the fixed model, S for "
            "side by side, Esc to leave)." if self._compare_mode == "original" else
            "Compare: the model as it stands, with what the fixes added in green (O for the original, S for side by "
            "side, N and P step through the changes, Esc to leave).")

    def rerun_checks(self) -> None:
        self._run_rules()

    # ---- rules ---------------------------------------------------------------------------------
    def _on_profile(self, profile: PrinterProfile) -> None:
        self.viewport.set_plate(profile, self.model)
        self._rerun()

    def _rerun(self) -> None:
        if self.model is not None:
            self._rerun_timer.start()

    def _run_rules(self, show_progress: bool = False) -> None:
        """Run every enabled check. A "Reapplying DfAM checks" box with a bar appears straight away when
        `show_progress` is set, otherwise only when the checks take longer than about half a second."""
        if self.model is None or self._running_rules or self.checks_held:
            return
        self._running_rules = True
        profile = self.panel.profile()
        rids = self.panel.enabled_rules()
        dlg = QProgressDialog("Reapplying DfAM checks...", "", 0, len(rids) + 1, self)
        dlg.setWindowTitle(APP_NAME)
        dlg.setCancelButton(None)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0 if show_progress else 600)
        dlg.setMinimumWidth(380)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        try:
            self.results = {}
            for i, rid in enumerate(rids):
                rule = self._rules[rid]
                dlg.setLabelText(f"Reapplying DfAM checks...   {rid}  {rule.title}")
                dlg.setValue(i)
                QApplication.processEvents()
                try:
                    self.results[rid] = run_rule(rule, self.model, profile)
                except Exception as exc:
                    self.results[rid] = RuleResult(rule_id=rid, summary=f"Check failed: {exc}")
                self.panel.set_result(rid, self.results[rid])         # its dot now, not when all ten are done
            dlg.setLabelText("Colouring the model...")
            dlg.setValue(len(rids))
            QApplication.processEvents()
        finally:
            self._running_rules = False
        self.combined = report.combined_result(self.results)
        self.panel.set_results(self.results, self.combined)
        self.viewport.set_results(self.results, {r.id: r.title for r in ALL_RULES})
        self._on_active_rule(self.panel.active_rule())
        worst = [r for r in self.results.values() if r.categories is not None]
        fails = sum(1 for r in worst if r.worst == 2)
        self.statusBar().showMessage(
            f"{self.model.describe().replace(chr(10), '  |  ')}   |   {len(self.results)} check(s) run, {fails} failing   |   "
            f"{profile.layer_label} layers, {profile.nozzle_mm:g} mm nozzle")
        dlg.setValue(len(rids) + 1)
        dlg.close()
        dlg.deleteLater()
        self.viewport.plotter.render()

    def _result_for(self, rid: str) -> RuleResult | None:
        if rid == "all":
            return self.combined
        return self.results.get(rid) if rid else None

    def _on_active_rule(self, rid: str) -> None:
        if self.viewport.previewing:
            self.viewport.clear_toolpaths()
            self._preview_result = None
        if self.viewport.comparing:
            self.viewport.clear_compare(render=False)
            self._sync_compare()
        self.viewport.clear_highlight()
        r = self._result_for(rid)
        if r is not None and r.categories is None:
            r = self.combined          # e.g. rule 09 has findings but no face colouring: keep the model coloured
        self.viewport.colour_by(r)
        self.panel._refresh_list()

    def _on_finding(self, f: Finding) -> None:
        self.viewport.highlight(f.triangles, f.centroid, f.lines, severity=f.severity)

    # ---- orientation -----------------------------------------------------------------------------
    def _apply_transform(self, matrix: np.ndarray, message: str, keep_camera: bool = False) -> None:
        """Rotate/move the mesh, re-seat it on the plate, redraw, and re-run every check."""
        if self.model is None:
            return
        matrix = np.asarray(matrix, dtype=float)
        self._stop_wizard()
        self.viewport.clear_toolpaths()
        self.viewport.clear_compare(render=False)
        self._preview_result = None
        v0 = np.array(self.model.mesh.vertices[0], dtype=float)
        self.model.transform(matrix)
        if self._original is not None:
            # the original goes wherever the model went: the same turn, and the same re-seating on the plate
            # (the model's own, not one worked out from the original, which may sit a fix lower or higher)
            full = np.array(matrix, dtype=float)
            full[:3, 3] += np.asarray(self.model.mesh.vertices[0], dtype=float) - (matrix[:3, :3] @ v0 + matrix[:3, 3])
            self._original.apply_transform(full)
            self._diff = None
            self._places, self._place = None, -1
        self.cum_rotation = matrix[:3, :3] @ self.cum_rotation
        if keep_camera:
            self.viewport.refresh_model(self.model)
        else:
            self.viewport.set_model(self.model, self.panel.profile())
        self._run_rules()
        self._sync_transform_panel()
        if self.checks_held:
            message = message.split(";")[0].rstrip(".") + " (checks held until Run DfAM Simulation Check)."
        self.statusBar().showMessage(message)
        self.modelTransformed.emit()

    def _sync_transform_panel(self, rotation: np.ndarray | None = None) -> None:
        """Show the rotation since load as static XYZ Euler angles, plus the current size."""
        tp = self.viewport.transform_panel
        if self.model is None:
            tp.set_absolute(0.0, 0.0, 0.0)
            tp.set_size(0.0, 0.0, 0.0)
            return
        R4 = np.eye(4)
        R4[:3, :3] = self.cum_rotation if rotation is None else rotation
        ax, ay, az = (float(np.degrees(a)) for a in tf.euler_from_matrix(R4, "sxyz"))
        tp.set_absolute(ax, ay, az)
        tp.set_size(*(float(v) for v in self.model.size))

    def _rotate_absolute(self, x: float, y: float, z: float) -> None:
        """Rotate so the rotation since load becomes the given XYZ Euler angles."""
        if self.model is None:
            return
        target = tf.euler_matrix(np.radians(x), np.radians(y), np.radians(z), "sxyz")[:3, :3]
        delta = target @ self.cum_rotation.T
        M = np.eye(4)
        M[:3, :3] = delta
        centre = self.model.bounds.mean(axis=0)
        M[:3, 3] = centre - delta @ centre
        self._apply_transform(M, f"Rotated to {x:g}°, {y:g}°, {z:g}° from as loaded; checks re-run.", keep_camera=True)

    def _rotate_to_loaded(self) -> None:
        """Undo every rotation since load, in place (the file is not reloaded)."""
        if self.model is None or np.allclose(self.cum_rotation, np.eye(3)):
            return
        delta = self.cum_rotation.T
        M = np.eye(4)
        M[:3, :3] = delta
        centre = self.model.bounds.mean(axis=0)
        M[:3, 3] = centre - delta @ centre
        self._apply_transform(M, "Back to the orientation the file was loaded in; checks re-run.", keep_camera=True)

    def _finish_rotate(self) -> None:
        """Done on the transform panel: leave rotate mode, then re-run every check with the progress box so
        the colouring is certainly fresh for the final orientation."""
        self.panel.set_mode("")
        self._run_rules(show_progress=True)
        self.statusBar().showMessage("Orientation applied (checks held until Run DfAM Simulation Check)." if self.checks_held
                                     else "Orientation applied; every check re-run.")

    def _on_rotation_preview(self, matrix) -> None:
        R = np.asarray(matrix, dtype=float)[:3, :3] @ self.cum_rotation
        self._sync_transform_panel(R)

    def _apply_orientation(self, rotation) -> None:
        self._apply_transform(rotation, "Model re-oriented and re-seated on the plate; all checks re-run.")

    def _rotate_step(self, axis: str, degrees: float) -> None:
        """Turn the part about its own centre around a world axis."""
        if self.model is None:
            return
        centre = self.model.bounds.mean(axis=0)
        direction = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}[axis]
        R = tf.rotation_matrix(np.radians(degrees), direction, point=centre)
        self._apply_transform(R, f"Rotated {degrees:+g}° about {axis.upper()}; checks re-run.", keep_camera=True)

    def _on_mode(self, mode: str) -> None:
        self.viewport.set_mode(mode or None)
        for act, name in ((self.act_rotate, "rotate"), (self.act_lay, "lay")):
            act.blockSignals(True)
            act.setChecked(mode == name)
            act.blockSignals(False)
        if mode == "rotate":
            msg = "Drag a ring to turn the part about that axis (5° steps on the ring, 45° inside it). R or the button to finish."
        elif mode == "lay":
            msg = "Click a highlighted face to lay it on the plate. F or the button to finish."
        else:
            msg = "Left-drag orbits the view."
        self.statusBar().showMessage(msg)

    def _on_model_rotated(self, matrix) -> None:
        self._apply_transform(np.asarray(matrix, dtype=float), "Part rotated and re-seated on the plate; checks re-run.",
                              keep_camera=True)

    def _auto_orient(self) -> None:
        if self.model is None:
            return
        label, R, score = best_orientation(self.model, self.panel.profile())
        if np.allclose(R, np.eye(4)):
            self.statusBar().showMessage(
                f"Already in the best orientation found: {score['support_area']:.0f} mm² of support, {score['height']:.0f} mm tall.")
            return
        self._apply_transform(R, f"Auto-oriented ({label}): {score['support_area']:.0f} mm² of support, "
                                 f"{score['height']:.0f} mm tall; checks re-run.")

    def _reset_orientation(self) -> None:
        if self.model is not None:
            self.open_path(self.model.path, checks="keep")
            self.statusBar().showMessage("Back to the orientation the file was loaded in.")

    def _on_wireframe(self, on: bool) -> None:
        self.viewport.set_wireframe(on)
        if self.act_wire.isChecked() != on:
            self.act_wire.blockSignals(True)
            self.act_wire.setChecked(on)
            self.act_wire.blockSignals(False)

    # ---- tutorial --------------------------------------------------------------------------------
    def offer_tutorial(self, demo: bool = False) -> None:
        """The welcome card, once per PC (ui/tutorial.py): after the licence box on a first start. In a demo it is
        shown whatever this PC has seen before, and nothing is recorded."""
        from layerwise.ui import tutorial
        s = tutorial.settings()
        if not demo:
            if s.value(tutorial.OFFERED_KEY, ""):
                return
            s.setValue(tutorial.OFFERED_KEY, "1")
        dlg = tutorial.WelcomeDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.start_tutorial("window")

    def start_tutorial(self, which: str) -> None:
        from layerwise.ui import tutorial
        if self.tour is not None and self.tour.active:
            self.tour.finish(False)
        if not self.licence_ok():
            return
        if self.model is not None and self.model.path != tutorial.bracket_path():
            # Paul, 08/12/2026: "prompt the user starting the tutorial will lose your current progress"
            ask = QMessageBox.question(
                self, "Start the tutorial",
                "The tutorial loads its own sample part. The model in the view will be replaced, and any fixes you "
                "have applied to it will be lost (the file on disk is untouched).\n\nStart the tutorial?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if ask != QMessageBox.StandardButton.Yes:
                return
        self.tour = tutorial.window_tour(self) if which == "window" else tutorial.fix_tour(self)
        self.tour.finished.connect(lambda done, w=which: self._tour_finished(w, done))
        self.tour.start()

    def _tour_finished(self, which: str, completed: bool) -> None:
        self.tour = None
        if which == "window" and completed:
            self.start_tutorial("fix")
        else:
            self.statusBar().showMessage("Tutorial closed. Both tours are in Help; sample parts are under File.")

    def import_sample_part(self) -> Path | None:
        """File > Import Sample Part (Paul, 18/12/2026): one of the seven sample parts, a different one each time,
        with its checks run. The tutorial does not come through here: it loads its own bracket."""
        from layerwise import samples
        if not self.licence_ok():
            return None
        path = samples.next_sample(self.model.path if self.model is not None else None)
        if path is None:
            QMessageBox.information(self, APP_NAME, "The sample parts are missing from this copy of LayerWise.")
            return None
        self.open_path(path, checks="now")
        self.statusBar().showMessage(f"Sample part: {samples.describe(path)}")
        return path

    # ---- licence ---------------------------------------------------------------------------------
    def licence_ok(self) -> bool:
        """True when the app may open models; otherwise shows the licence dialog and re-checks."""
        st = licence.status()
        if st.allowed:
            self._licence_banner(st)
            return True
        self.show_licence(first_run=st.state == "none")
        st = licence.status()
        self._licence_banner(st)
        return st.allowed

    def show_licence(self, first_run: bool = False, demo: bool = False) -> None:
        dlg = LicenceDialog(self, first_run=first_run, demo=demo)
        dlg.exec()
        self._licence_banner(licence.status())

    def _licence_banner(self, st: licence.Status) -> None:
        name = self.model.path.name if self.model else ""
        tail = f"  -  {name}" if name else ""
        if st.state == "trial":
            self.setWindowTitle(f"{APP_NAME} {__version__}  (trial, {st.days_left} day{'s' if st.days_left != 1 else ''} left){tail}")
        elif st.state == "expired":
            self.setWindowTitle(f"{APP_NAME} {__version__}  (trial ended, licence needed){tail}")
        else:
            self.setWindowTitle(f"{APP_NAME} {__version__}{tail}")

    # ---- run everything --------------------------------------------------------------------------
    def run_simulation(self) -> None:
        """Run DfAM Simulation Check: every check on, colour the model by all checks, run with the progress box.
        Also the way out of a hold: from here on the checks re-run live as the part moves, until the next file."""
        if self.model is None:
            QMessageBox.information(self, APP_NAME, "Open a model first.")
            return
        self._rerun_timer.stop()
        self.checks_held = False                     # it runs everything: the hold is over
        self.panel.set_held(False)
        self.panel.enable_all_rules()
        self.panel.select_all_checks()
        self._run_rules(show_progress=True)
        self.statusBar().showMessage(
            f"Simulation complete: {len(self.results)} checks run, coloured by the worst result per face.")

    # ---- G-code preview (OrcaSlicer) ------------------------------------------------------------
    def _load_preview_settings(self) -> engine.PreviewSettings:
        ps = engine.PreviewSettings()
        try:
            ps.walls = int(self.settings.value("preview/walls", ps.walls))
            ps.top_layers = int(self.settings.value("preview/top", ps.top_layers))
            ps.bottom_layers = int(self.settings.value("preview/bottom", ps.bottom_layers))
            ps.infill_pattern = str(self.settings.value("preview/infill", ps.infill_pattern))
            ps.infill_density = int(self.settings.value("preview/density", ps.infill_density))
        except (TypeError, ValueError):
            ps = engine.PreviewSettings()
        return ps

    def _save_preview_settings(self) -> None:
        ps = self.panel.preview_settings()
        self.settings.setValue("preview/walls", ps.walls)
        self.settings.setValue("preview/top", ps.top_layers)
        self.settings.setValue("preview/bottom", ps.bottom_layers)
        self.settings.setValue("preview/infill", ps.infill_pattern)
        self.settings.setValue("preview/density", ps.infill_density)

    def preview_gcode(self) -> None:
        """Preview G-code: slice the current mesh with the engine off the UI thread, then draw the toolpaths."""
        if self.model is None:
            QMessageBox.information(self, APP_NAME, "Open a model first.")
            return
        if self._preview_worker is not None:
            return
        self.compare(False)
        exe = engine.find_engine()
        if exe is None:
            QMessageBox.warning(self, APP_NAME, "The slicing engine is missing from this copy of LayerWise.\n\n"
                                "Reinstall LayerWise to put it back.")
            return
        profile = self.panel.profile()
        settings = self.panel.preview_settings()
        key = engine.mesh_key(self.model.mesh, profile, settings)
        cached = self._preview_cache.get(key)
        if cached is not None:
            self._show_preview(cached)
            return
        dlg = QProgressDialog("Slicing the part...", "Cancel", 0, 0, self)
        dlg.setWindowTitle(APP_NAME)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setMinimumWidth(380)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.show()
        QApplication.processEvents()
        worker = _SliceWorker(exe, self.model.mesh, profile, settings, self)
        self._preview_worker = worker

        def finish() -> None:
            dlg.close()
            dlg.deleteLater()
            self._preview_worker = None
            worker.deleteLater()

        def on_done(result: object) -> None:
            cancelled = dlg.wasCanceled()
            finish()
            if cancelled or not isinstance(result, engine.SliceResult):
                self.statusBar().showMessage("Preview cancelled.")
                return
            if len(self._preview_cache) >= 6:
                self._preview_cache.pop(next(iter(self._preview_cache)))
            self._preview_cache[key] = result
            self._show_preview(result)

        def on_failed(message: str, details: str) -> None:
            cancelled = dlg.wasCanceled()
            finish()
            if cancelled:
                self.statusBar().showMessage("Preview cancelled.")
                return
            self.statusBar().showMessage("The part could not be sliced.")
            box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME, "The part could not be sliced.", parent=self)
            box.setInformativeText(message)
            if details:
                box.setDetailedText(details)
            box.setStandardButtons(QMessageBox.StandardButton.Ok)
            box.exec()

        worker.done.connect(on_done)
        worker.failed.connect(on_failed)
        worker.start()

    def _show_preview(self, result: engine.SliceResult) -> None:
        self._preview_result = result
        self.viewport.show_toolpaths(result.toolpaths)
        tp = result.toolpaths
        self.statusBar().showMessage(
            f"{self.model.name}   |   sliced in {result.seconds:.1f} s   |   "
            f"{tp.n_layers} layers, {len(tp):,} moves   |   {result.settings.label()}   |   "
            f"{result.profile.layer_label} layers, {result.profile.nozzle_mm:g} mm nozzle"
            + ("   |   sliced WITH the slicer's supports (see the note)" if result.note else ""))
        if result.note and not getattr(result, "_told", False):
            result._told = True                          # once for this slice, not every time it is shown again
            QMessageBox.information(self, APP_NAME, result.note)

    def exit_preview(self) -> None:
        if not self.viewport.previewing:
            return
        self.viewport.clear_toolpaths()
        self._preview_result = None
        self._on_active_rule(self.panel.active_rule())
        self.statusBar().showMessage("Back to the checks.")

    def _escape(self) -> None:
        # This shortcut gets Esc before the tour's card does, so Esc never skipped the tour as its card promises
        # (found by the tutorial walk, 09/12/2026): while a tour runs, Esc is Skip.
        if self.tour is not None and self.tour.active:
            self.tour.skip()
            return
        if self.wizard is not None and self.wizard.active:
            self.wizard.stop()
        elif self.viewport.comparing:
            self.compare(False)
        elif self.viewport.previewing:
            self.exit_preview()
        elif self.viewport.mode():
            self.panel.set_mode("")

    # ---- theme ----------------------------------------------------------------------------------
    def toggle_theme(self) -> None:
        self.set_theme("dark" if brand.CURRENT == "light" else "light")

    def set_theme(self, name: str) -> None:
        """Switch light/dark everywhere and remember it (QSettings "theme")."""
        brand.set_theme(name)
        self.settings.setValue("theme", name)
        QApplication.instance().setStyleSheet(brand.STYLESHEET)
        self.panel.apply_theme()
        rid = self.panel.active_rule()
        r = self._result_for(rid)
        if r is not None and r.categories is None:
            r = self.combined
        self.viewport.apply_theme(r)
        self.statusBar().showMessage(f"{'Dark' if name == 'dark' else 'Light'} theme.")

    # ---- misc -----------------------------------------------------------------------------------
    def _screenshot(self) -> None:
        if self.model is None:
            return
        start = str(Path(self.settings.value("last_dir", str(Path.home()))) / (self.model.path.stem + "_layerwise.png"))
        path, _ = QFileDialog.getSaveFileName(self, "Save screenshot", start, "PNG image (*.png)")
        if path:
            self.viewport.screenshot(path)
            self.statusBar().showMessage(f"Saved {path}")

    # ---- report ---------------------------------------------------------------------------------
    def export_report(self, path: str | Path | None = None) -> Path | None:
        """Write the HTML report. With no path, asks where (default: next to the model). Returns the file written."""
        if self.model is None:
            QMessageBox.information(self, APP_NAME, "Open a model first.")
            return None
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Export report", str(report.default_path(self.model)),
                                                  "HTML report (*.html)")
            if not path:
                return None
        path = Path(path)
        self.statusBar().showMessage("Rendering report views...")
        self.repaint()
        coloured_by = "all" if self.combined is not None else ""
        preview = self._preview_capture()
        with self._capturing(coloured_by) as capture:
            shots = capture(coloured_by, report.VIEWS_HTML)
        from layerwise import report3d
        changed = self.model_diff()
        view3d = report3d.View3D(self.model.mesh, self.combined.categories if self.combined is not None else None,
                                 self._original if changed is not None else None, changed)
        doc = report.build_report(self.model, self.panel.profile(), self.results, ALL_RULES, shots, coloured_by, preview,
                                  view3d)
        try:
            report.write_report(path, doc)
        except OSError as exc:
            self.statusBar().showMessage("Report not written.")
            QMessageBox.critical(self, APP_NAME, f"Could not write {path.name}:\n\n{exc}")
            return None
        self.statusBar().showMessage(f"Report saved to {path}")
        return path

    def export_pdf(self, path: str | Path | None = None) -> Path | None:
        """Write the PDF report: six views beside the pass/fail list, then every rule with its findings and,
        for the rules that struggle or fail, the part coloured by that rule."""
        if self.model is None:
            QMessageBox.information(self, APP_NAME, "Open a model first.")
            return None
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Export PDF report", str(report.default_pdf_path(self.model)),
                                                  "PDF report (*.pdf)")
            if not path:
                return None
        path = Path(path)
        self.statusBar().showMessage("Rendering report views...")
        self.repaint()
        coloured_by = "all" if self.combined is not None else ""
        preview = self._preview_capture()
        with self._capturing(coloured_by) as capture:
            views = capture(coloured_by, report.VIEWS_PDF)
            rule_views = {rid: capture(rid, report.VIEWS_RULE)
                          for rid, r in self.results.items() if r.categories is not None and r.worst >= 1}
        try:
            report.build_pdf(path, self.model, self.panel.profile(), self.results, ALL_RULES, views, rule_views, coloured_by, preview)
        except OSError as exc:
            self.statusBar().showMessage("Report not written.")
            QMessageBox.critical(self, APP_NAME, f"Could not write {path.name}:\n\n{exc}")
            return None
        self.statusBar().showMessage(f"PDF report saved to {path}")
        return path

    def export_step(self, path: str | Path | None = None) -> Path | None:
        """Export STEP (the viewport button, the File menu, the wizard's Finish): the solid as it stands, with
        any fixes applied and the orientation as shown. Returns the path written, or None."""
        if self.model is None or self.model.shape is None:
            QMessageBox.information(self, APP_NAME, "Export STEP needs a model loaded from a STEP file.")
            return None
        if path is None:
            src = Path(self.model.path)
            default = src.with_name(src.stem + "_fixed.step")
            chosen, _ = QFileDialog.getSaveFileName(self, "Export STEP", str(default), "STEP (*.step *.stp)")
            if not chosen:
                return None
            path = chosen
        path = Path(path)
        try:
            self.model.export_step(path)
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, f"Could not write {path.name}:\n\n{exc}")
            return None
        self.statusBar().showMessage(f"STEP written to {path}")
        return path

    def export_model(self, fmt: str, path: str | Path | None = None) -> Path | None:
        """Download as: the model as it sits (orientation and fixes included) as STEP, STL, OBJ or 3MF."""
        if self.model is None:
            QMessageBox.information(self, APP_NAME, "Open a model first.")
            return None
        fmt = fmt.lower()
        if fmt == "step":
            return self.export_step(path)
        if fmt not in ("stl", "obj", "3mf"):
            return None
        if path is None:
            src = Path(self.model.path)
            default = src.with_name(f"{src.stem}_layerwise.{fmt}")
            chosen, _ = QFileDialog.getSaveFileName(self, f"Download as {fmt.upper()}", str(default),
                                                    f"{fmt.upper()} (*.{fmt})")
            if not chosen:
                return None
            path = chosen
        path = Path(path)
        try:
            self.model.mesh.export(str(path), file_type=fmt)
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, f"Could not write {path.name}:\n\n{exc}")
            return None
        self.statusBar().showMessage(f"{fmt.upper()} written to {path}")
        return path

    def export_schematic(self, path: str | Path | None = None, levels: dict[str, str] | None = None,
                         datum: str = "bl", look: "schematic.Look | None" = None) -> Path | None:
        """Create Schematics PDF: a one-page drawing sheet (schematic.py). A STEP part's top, front and right
        views are line drawings projected by the kernel (drawing.py) and only its isometric is a picture. A
        mesh's four views are all pictures, captured plain on white with the plate hidden and a parallel camera,
        so the silhouettes measure true. Either way the views are the third-angle set round one front, so they
        line up; the viewport is put back afterwards. `levels` is how much each line view is dimensioned (view
        key -> basic, standard or complete; the suggested level where a view is not named) and `datum`
        the corner the positions are measured from. With no `path` (from the menu) a STEP part brings up the
        picker (ui/schematic_dialog.py), which chooses all three; a mesh just asks where to save."""
        if self.model is None:
            QMessageBox.information(self, APP_NAME, "Open a model first.")
            return None
        if self.checks_held:
            self.run_simulation()                    # the notes box lists each check's verdict
        look = look or schematic.Look.load(self.settings)      # the standard and colours last chosen in the picker
        ask = path is None                          # from the menu: the picker, or the save box when only pictures can be made
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            lines = drawing.make(self.model)         # a STEP part from the kernel, a mesh from its facets
        except Exception:                            # neither could project it: the pictures still can
            lines = None
        finally:
            QApplication.restoreOverrideCursor()
        front = lines.front if lines is not None else drawing.CUBE_FRONT
        frames = drawing.frames(front)
        vp = self.viewport
        plotter = vp.plotter
        camera_before = plotter.camera_position
        active = self.panel.active_rule()
        if vp.previewing:
            self.exit_preview()
        vp.clear_highlight()
        vp.gizmos_visible(False)
        vp.toolpaths_visible(False)
        vp.plate_visible(False)
        plotter.set_background("white")
        plotter.enable_parallel_projection()
        vp.colour_by(None)
        views: dict[str, bytes] = {}
        try:
            for key in schematic.VIEW_ORDER:
                if key == "iso":
                    vp.view_direction(drawing.iso_eye(front))
                elif lines is not None:
                    continue                         # drawn from the kernel's lines, no picture needed
                else:
                    eye, xdir = frames[key]
                    vp.view_direction(eye, viewup=np.cross(eye, xdir))
                views[key] = report.png_bytes(plotter, self.model.bounds, margin=0.10)
        finally:
            plotter.disable_parallel_projection()
            plotter.set_background(brand.VIEW_BOTTOM, top=brand.VIEW_TOP)
            vp.plate_visible(True)
            vp.colour_by(self._result_for(active))
            vp.gizmos_visible(True)
            vp.toolpaths_visible(True)
            plotter.camera_position = camera_before
            plotter.render()
        box = None
        if ask and lines is not None:
            from layerwise.ui.schematic_dialog import SchematicDialog
            try:
                box = SchematicDialog(self.model, lines, self.panel.profile(), self.results, ALL_RULES, views, self.settings, self)
            except Exception:                        # a part the dimensions cannot be worked out for: the plain sheet
                box, lines = None, None if self.model.kind != "brep" else lines
                levels = {k: dimensions.PLAIN for k in dimensions.VIEW_KEYS}
        if box is not None:
            if box.exec() != QDialog.DialogCode.Accepted or box.path is None:
                return None
            path, levels, datum, look = box.path, box.levels, box.datum, box.look
        elif ask:
            chosen, _ = QFileDialog.getSaveFileName(self, "Create Schematics PDF", str(schematic.default_path(self.model)),
                                                    "PDF (*.pdf)")
            if not chosen:
                return None
            path = chosen
        path = Path(path)
        try:
            dims = None
            if lines is not None:
                try:
                    dims = dimensions.plan(self.model, lines, {**dimensions.suggest(self.model, lines, datum), **(levels or {})}, datum,
                                           look.standard)
                except Exception:                    # the line views with their overall sizes are still worth having
                    dims = None
            schematic.build_schematic(path, self.model, self.panel.profile(), self.results, ALL_RULES, views, lines, dims, datum, look)
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, f"Could not write {path.name}:\n\n{exc}")
            return None
        self.statusBar().showMessage(f"Schematics PDF written to {path}")
        return path

    def export_dialog(self) -> Path | None:
        """The Export button: pick PDF or HTML and a location, write it, optionally open it."""
        if self.model is None:
            QMessageBox.information(self, APP_NAME, "Open a model first.")
            return None
        if self.checks_held:
            self.run_simulation()                    # a report of no checks is no report
        last = str(self.settings.value("export_format", "pdf"))
        dlg = ExportDialog({"pdf": report.default_pdf_path(self.model), "html": report.default_path(self.model)},
                           self, initial=last if last in ("pdf", "html") else "pdf")
        if dlg.exec() != ExportDialog.DialogCode.Accepted:
            return None
        fmt, path = dlg.format(), dlg.chosen_path()
        self.settings.setValue("export_format", fmt)
        written = self.export_pdf(path) if fmt == "pdf" else self.export_report(path)
        if written is not None and dlg.open_after.isChecked():
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(written)))
        return written

    def _capturing(self, coloured_by: str):
        """Context manager: yields capture(rule_id, views) -> screenshots, and puts the viewport back afterwards."""
        from contextlib import contextmanager

        @contextmanager
        def _ctx():
            plotter = self.viewport.plotter
            camera_before = plotter.camera_position
            active = self.panel.active_rule()
            self.compare(False)
            self.viewport.clear_highlight()
            self.viewport.gizmos_visible(False)
            self.viewport.toolpaths_visible(False)

            def capture(rid: str, views) -> list[report.Screenshot]:
                self.viewport.colour_by(self._result_for(rid))
                tag = (" coloured by all checks" if rid == "all" else f" coloured by rule {rid}") if rid else ""
                shots: list[report.Screenshot] = []
                for key, label in views:
                    self.viewport.view_from(key)
                    shots.append(report.Screenshot(f"{label}{tag}", report.png_bytes(plotter, self.model.bounds), key))
                return shots

            try:
                yield capture
            finally:
                self.viewport.colour_by(self._result_for(active))
                self.viewport.gizmos_visible(True)
                self.viewport.toolpaths_visible(True)
                plotter.camera_position = camera_before
                plotter.render()
        return _ctx()

    def _preview_capture(self) -> report.PreviewInfo | None:
        """An isometric capture of the toolpaths for the report, when a preview is showing."""
        res = self._preview_result
        if res is None or not self.viewport.previewing:
            return None
        from layerwise.slicer import gcode
        plotter = self.viewport.plotter
        camera_before = plotter.camera_position
        self.viewport.gizmos_visible(False)
        try:
            self.viewport.view_from("iso")
            png = report.png_bytes(plotter, self.model.bounds)
        finally:
            self.viewport.gizmos_visible(True)
            plotter.camera_position = camera_before
            plotter.render()
        tp = res.toolpaths
        lengths = tp.length_by_feature()
        return report.PreviewInfo(png=png, settings=res.settings.label(), generator="",
                                  seconds=res.seconds, layers=tp.n_layers, moves=len(tp), lengths=lengths,
                                  colours={f: gcode.colour_of(f) for f in lengths})

    def _set_ui_scale(self, scale: float) -> None:
        """View > UI size: save the choice, then restart so Qt's scale factor can take it (it is read before the
        application exists). The open model is passed to the new process so it comes straight back."""
        from layerwise.app import ui_scale
        if abs(scale - ui_scale()) < 1e-6:
            return
        box = QMessageBox(QMessageBox.Icon.Question, APP_NAME,
                          f"LayerWise restarts to show everything at {scale * 100:.0f}%.",
                          QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel, self)
        box.setInformativeText("The open model is reloaded after the restart." if self.model is not None else "")
        if box.exec() != QMessageBox.StandardButton.Ok:
            for a in self._ui_scale_group.actions():
                a.setChecked(abs(float(a.data()) - ui_scale()) < 1e-6)
            return
        self.settings.setValue("ui_scale", float(scale))
        self.settings.sync()
        self._restart()

    def restart_demo(self) -> None:
        """DEMO MODE (temporary, Paul 10/12/2026: "relaunches the software like it was installed the first time, so
        it gives all the prompts for a first time user... to show the software to my team"). Starts a fresh copy
        with --demo and closes this one. The new copy opens in the light style with no model, shows the licence
        box as a new PC sees it (the trial offer), then the style choice and the welcome card. Nothing saved on
        this PC is changed: the licence stays, and the style goes back to the saved one when the demo closes."""
        ask = QMessageBox.question(
            self, "Demo mode",
            "LayerWise will close and start again the way a first-time user sees it: the licence box with the trial "
            "offer, the style choice, then the welcome card and the tutorial.\n\nYour licence and your settings are "
            "not changed. The model in the view is closed.\n\nRestart in demo mode?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes)
        if ask == QMessageBox.StandardButton.Yes:
            self._restart(extra=["--demo"], keep_model=False)

    def _restart(self, extra: list[str] | None = None, keep_model: bool = True) -> None:
        """Start a fresh copy of the app with the same model and flags, then close this one."""
        import sys
        from PySide6.QtCore import QProcess
        args = [a for a in sys.argv[1:] if a.startswith("-") and a not in ("--screenshot", "--preview", "--demo")]
        args += list(extra or [])
        if keep_model and self.model is not None and getattr(self.model, "path", None):
            args.append(str(self.model.path))
        if getattr(sys, "frozen", False):
            program, argv = sys.executable, args
        else:
            program, argv = sys.executable, ["-m", "layerwise", *args]
        QProcess.startDetached(program, argv)
        QApplication.instance().quit()

    def _about(self) -> None:
        QMessageBox.about(
            self, f"About {APP_NAME}",
            f"<b style='color:#142A79;font-size:14pt'>{APP_NAME} {__version__}</b><br>"
            "DfAM checker for FDM 3D printing.<br><br>"
            "Loads STEP, STL, OBJ and 3MF models and checks them against the ten rules of the DfAM cheat sheet.<br><br>"
            "CDG 3D TECH &nbsp;|&nbsp; designed by Paul Sharman<br><br>"
            "<span style='color:#808080;font-size:8pt'>Print preview uses a third-party slicing engine, included as a "
            "separate program; its licence and notice are in the engine folder of this installation.</span>")

    def dragEnterEvent(self, e: QDragEnterEvent) -> None:
        if e.mimeData().hasUrls():
            for u in e.mimeData().urls():
                if Path(u.toLocalFile()).suffix.lower() in SUPPORTED_EXTENSIONS:
                    e.acceptProposedAction()
                    return

    def dropEvent(self, e: QDropEvent) -> None:
        for u in e.mimeData().urls():
            p = Path(u.toLocalFile())
            if p.suffix.lower() in SUPPORTED_EXTENSIONS:
                self.open_path(p)
                return
