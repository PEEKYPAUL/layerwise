"""Main window: side panel on the left, viewport on the right, drag-and-drop, menus."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QDragEnterEvent, QDropEvent, QKeySequence
from PySide6.QtWidgets import QFileDialog, QMainWindow, QMessageBox, QSplitter

from layerwise import APP_NAME, __version__, report
from layerwise.model import LoadedModel, SUPPORTED_EXTENSIONS, load_model
from layerwise.model.loader import FILE_FILTER
from layerwise.rules import ALL_RULES, Finding, PrinterProfile, RuleResult
from layerwise.ui.side_panel import SidePanel
from layerwise.ui.viewport import Viewport


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1400, 860)
        self.setAcceptDrops(True)
        self.settings = QSettings("CDG 3D TECH", APP_NAME)

        self.model: LoadedModel | None = None
        self.results: dict[str, RuleResult] = {}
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
        a = QAction("&Reload", self)
        a.setShortcut(QKeySequence("F5"))
        a.triggered.connect(lambda: self.open_path(self.model.path) if self.model else None)
        m.addAction(a)
        m.addSeparator()
        a = QAction("Save &screenshot...", self)
        a.triggered.connect(self._screenshot)
        m.addAction(a)
        a = QAction("Export &report (HTML)...", self)
        a.setShortcut(QKeySequence("Ctrl+E"))
        a.setToolTip("Write a self-contained HTML report with the findings and two views of the model.")
        a.triggered.connect(lambda: self.export_report())
        m.addAction(a)
        m.addSeparator()
        a = QAction("E&xit", self)
        a.setShortcut(QKeySequence.StandardKey.Quit)
        a.triggered.connect(self.close)
        m.addAction(a)

        v = self.menuBar().addMenu("&View")
        for label, key, sc in (("Isometric", "iso", "1"), ("Top", "top", "2"), ("Front", "front", "3"),
                               ("Right", "right", "4"), ("From below", "under", "5")):
            a = QAction(label, self)
            a.setShortcut(QKeySequence(sc))
            a.triggered.connect(lambda _c, k=key: self.viewport.view_from(k))
            v.addAction(a)
        v.addSeparator()
        a = QAction("Reset camera", self)
        a.setShortcut(QKeySequence("Home"))
        a.triggered.connect(self.viewport.reset_camera)
        v.addAction(a)

        h = self.menuBar().addMenu("&Help")
        a = QAction("&About LayerWise", self)
        a.triggered.connect(self._about)
        h.addAction(a)

    # ---- loading -------------------------------------------------------------------------------
    def open_dialog(self) -> None:
        start = self.settings.value("last_dir", str(Path.home()))
        path, _ = QFileDialog.getOpenFileName(self, "Open model", start, FILE_FILTER)
        if path:
            self.open_path(path)

    def open_path(self, path: str | Path) -> None:
        path = Path(path)
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            QMessageBox.warning(self, APP_NAME, f"Unsupported file type: {path.suffix}\nSupported: STEP, STL, OBJ, 3MF")
            return
        self.statusBar().showMessage(f"Loading {path.name}...")
        self.repaint()
        try:
            model = load_model(path)
        except Exception as exc:  # show the user, do not crash
            self.statusBar().showMessage("Load failed.")
            QMessageBox.critical(self, APP_NAME, f"Could not load {path.name}:\n\n{exc}")
            return
        self.model = model
        self.settings.setValue("last_dir", str(path.parent))
        self.setWindowTitle(f"{APP_NAME} {__version__}  -  {path.name}")
        self.panel.set_model_text(model.describe() + ("\n" + "\n".join(model.load_notes) if model.load_notes else ""))
        self.viewport.set_model(model, self.panel.profile())
        self._run_rules()

    # ---- rules ---------------------------------------------------------------------------------
    def _on_profile(self, profile: PrinterProfile) -> None:
        self.viewport.set_plate(profile, self.model)
        self._rerun()

    def _rerun(self) -> None:
        if self.model is not None:
            self._rerun_timer.start()

    def _run_rules(self) -> None:
        if self.model is None:
            return
        profile = self.panel.profile()
        self.results = {}
        for rid in self.panel.enabled_rules():
            rule = self._rules[rid]
            try:
                self.results[rid] = rule.run(self.model, profile)
            except Exception as exc:
                self.results[rid] = RuleResult(rule_id=rid, summary=f"Check failed: {exc}")
        self.panel.set_results(self.results)
        self._on_active_rule(self.panel.active_rule())
        worst = [r for r in self.results.values() if r.categories is not None]
        fails = sum(1 for r in worst if r.worst == 2)
        self.statusBar().showMessage(
            f"{self.model.describe().replace(chr(10), '  |  ')}   |   {len(self.results)} check(s) run, {fails} failing   |   "
            f"{profile.layer_label} layers, {profile.nozzle_mm:g} mm nozzle")

    def _on_active_rule(self, rid: str) -> None:
        self.viewport.clear_highlight()
        self.viewport.colour_by(self.results.get(rid) if rid else None)
        self.panel._refresh_list()

    def _on_finding(self, f: Finding) -> None:
        self.viewport.highlight(f.triangles, f.centroid, f.lines)

    def _apply_orientation(self, rotation) -> None:
        if self.model is None:
            return
        self.model.transform(rotation)
        self.viewport.set_model(self.model, self.panel.profile())
        self._run_rules()
        self.statusBar().showMessage("Model re-oriented and re-seated on the plate; all checks re-run.")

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
        coloured_by = report.worst_coloured_rule(self.results)
        shots = self._report_screenshots(coloured_by)
        doc = report.build_report(self.model, self.panel.profile(), self.results, ALL_RULES, shots, coloured_by)
        try:
            report.write_report(path, doc)
        except OSError as exc:
            self.statusBar().showMessage("Report not written.")
            QMessageBox.critical(self, APP_NAME, f"Could not write {path.name}:\n\n{exc}")
            return None
        self.statusBar().showMessage(f"Report saved to {path}")
        return path

    def _report_screenshots(self, coloured_by: str) -> list[report.Screenshot]:
        """Isometric and from-below views coloured by `coloured_by`, then the viewport is put back as it was."""
        plotter = self.viewport.plotter
        camera_before = plotter.camera_position
        active = self.panel.active_rule()
        self.viewport.clear_highlight()
        self.viewport.colour_by(self.results.get(coloured_by) if coloured_by else None)
        rule_title = f" coloured by rule {coloured_by}" if coloured_by else ""
        shots: list[report.Screenshot] = []
        try:
            for key, label in (("iso", "Isometric"), ("under", "From below")):
                self.viewport.view_from(key)
                shots.append(report.Screenshot(f"{label}{rule_title}", report.png_bytes(plotter)))
        finally:
            self.viewport.colour_by(self.results.get(active) if active else None)
            plotter.camera_position = camera_before
            plotter.render()
        return shots

    def _about(self) -> None:
        QMessageBox.about(
            self, f"About {APP_NAME}",
            f"<b style='color:#142A79;font-size:14pt'>{APP_NAME} {__version__}</b><br>"
            "DfAM checker for FDM 3D printing.<br><br>"
            "Loads STEP, STL, OBJ and 3MF models and checks them against the ten rules of the DfAM cheat sheet.<br><br>"
            "CDG 3D TECH &nbsp;|&nbsp; designed by Paul Sharman")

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
