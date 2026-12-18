"""Left-hand panel: printer profile, rule toggles, and the findings list."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
                               QLabel, QListView, QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea,
                               QSizePolicy, QSpinBox, QSplitter, QToolButton, QVBoxLayout, QWidget)

from layerwise import brand
from layerwise.rules import ALL_RULES, Finding, PrinterProfile, RuleResult, Severity
from layerwise.slicer.engine import INFILL_PATTERNS, PreviewSettings

OPTIONAL_RULES = ("10",)      # checks that sit outside the DfAM list and are off unless ticked

LAYER_HEIGHTS = [0.05, 0.08, 0.1, 0.12, 0.15, 0.16, 0.2, 0.24, 0.28, 0.3]
ROTATE_STEPS = [90.0, 45.0, 15.0, 5.0, 1.0]
NOZZLES = [0.25, 0.4, 0.5, 0.6, 0.8, 1.0]
LINE_WIDTH_FACTOR = 1.125      # extrusion width as a multiple of the nozzle (0.4 -> 0.45), the slicer default

SEVERITY_COLOUR = {Severity.OK: brand.OK, Severity.WARN: brand.WARN, Severity.FAIL: brand.FAIL, Severity.NEUTRAL: brand.LIGHT_GREY,
                   Severity.SUPPORT: brand.SUPPORT}


def _dot(colour: str, size: int = 10) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(colour))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(0, 0, size, size)
    p.end()
    return pm


def _export_icon(colour: str = "#FFFFFF", size: int = 22) -> QIcon:
    """A tray with an arrow rising out of it."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(colour), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    # tray
    path = QPainterPath()
    path.moveTo(4, 12)
    path.lineTo(4, 19)
    path.lineTo(18, 19)
    path.lineTo(18, 12)
    p.drawPath(path)
    # arrow
    p.drawLine(QPointF(11, 15), QPointF(11, 3))
    p.drawLine(QPointF(11, 3), QPointF(7, 7))
    p.drawLine(QPointF(11, 3), QPointF(15, 7))
    p.end()
    return QIcon(pm)


def _theme_icon(dark: bool, colour: str, size: int = 22) -> QIcon:
    """A sun while the light theme is on (click for dark), a moon while dark is on (click for light)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = QColor(colour)
    if dark:
        path = QPainterPath()
        path.addEllipse(QRectF(4, 3, 15, 15))
        bite = QPainterPath()
        bite.addEllipse(QRectF(8.5, 0.5, 14, 14))
        p.fillPath(path.subtracted(bite), c)
    else:
        p.setBrush(c)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(size / 2, size / 2), 4.2, 4.2)
        pen = QPen(c, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        import math
        for k in range(8):
            a = math.radians(k * 45)
            r0, r1 = 6.6, 9.4
            p.drawLine(QPointF(size / 2 + r0 * math.cos(a), size / 2 + r0 * math.sin(a)),
                       QPointF(size / 2 + r1 * math.cos(a), size / 2 + r1 * math.sin(a)))
    p.end()
    return QIcon(pm)


class _FitPane(QWidget):
    """A pane that is never shorter than its content at the width it has.

    The findings pane holds a word-wrapped summary, and a splitter sizes a pane from its minimum size hint, which
    counts a wrapping label as one line. With the third row of buttons (0.6.4) the pane sat exactly at that
    minimum, so a two-line summary pushed the list about 10 px over the Run button at every window size (Paul,
    10/12/2026: the tutorial's box round the findings ran over the button). The real minimum, height for width,
    is set here whenever the pane is resized or its layout changes, and the splitter honours it."""

    def _fit(self) -> None:
        lay = self.layout()
        if lay is None or self.width() <= 0:
            return
        h = lay.totalMinimumHeightForWidth(self.width()) if lay.hasHeightForWidth() else lay.totalMinimumSize().height()
        if h > 0 and h != self.minimumHeight():
            self.setMinimumHeight(h)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def event(self, event) -> bool:
        handled = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest:
            self._fit()
        return handled


class SidePanel(QWidget):
    profileChanged = Signal(PrinterProfile)
    themeToggled = Signal()
    ruleToggled = Signal(str, bool)          # rule id, on/off
    activeRuleChanged = Signal(str)          # which rule's colouring to show in the viewport
    findingSelected = Signal(object)         # Finding
    applyOrientation = Signal(object)        # 4x4 numpy rotation from an orientation finding
    openRequested = Signal()
    viewRequested = Signal(str)
    rotateRequested = Signal(str, float)     # axis "x"/"y"/"z", degrees (signed)
    modeChanged = Signal(str)                # "" (orbit), "rotate" (ring gizmo) or "lay" (lay on face)
    autoOrientRequested = Signal()
    resetOrientationRequested = Signal()
    runRequested = Signal()
    previewRequested = Signal()              # Preview G-code: slice the part and draw the toolpaths
    previewSettingsChanged = Signal()                  # Run Simulation: every check on, colour by all checks, run
    exportRequested = Signal()               # Export As > DfAM Overview Document: the report dialog (PDF or HTML)
    schematicRequested = Signal()            # Export As > Schematics PDF: the drawing sheet
    downloadRequested = Signal(str)          # Export As > Download as: "step", "stl", "obj" or "3mf"
    scanFixRequested = Signal()              # Scan and Fix: the STEP-only repair wizard
    wireframeToggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SidePanel")
        self.setMinimumWidth(390)
        self.setMaximumWidth(480)
        self._rule_boxes: dict[str, QCheckBox] = {}
        self._rule_status: dict[str, QLabel] = {}
        self._results: dict[str, RuleResult] = {}
        self._combined: RuleResult | None = None
        self._held = False                        # the checks wait for Run DfAM Simulation Check (set_held)
        self._updating = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        vsplit = QSplitter(Qt.Orientation.Vertical)
        outer.addWidget(vsplit)

        # Top: the controls, scrollable. Bottom: the findings, always visible.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        vsplit.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(6)

        findings = _FitPane()
        fl = QVBoxLayout(findings)
        fl.setContentsMargins(14, 6, 14, 10)
        fl.setSpacing(4)
        vsplit.addWidget(findings)
        vsplit.setCollapsible(1, False)
        vsplit.setStretchFactor(0, 3)
        vsplit.setStretchFactor(1, 2)
        vsplit.setSizes([520, 340])

        # ---- header: logo left, the light/dark toggle top right
        head = QHBoxLayout()
        self.logo = QLabel()
        head.addWidget(self.logo, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(1)
        self.btn_theme = QToolButton()
        self.btn_theme.setObjectName("ThemeToggle")
        self.btn_theme.setAutoRaise(True)
        self.btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme.setFixedSize(30, 30)
        self.btn_theme.clicked.connect(self.themeToggled.emit)
        head.addWidget(self.btn_theme, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        lay.addLayout(head)
        self.apply_theme()

        self.btn_open = QPushButton("Open model...")
        self.btn_open.clicked.connect(self.openRequested.emit)
        lay.addWidget(self.btn_open)
        self.lbl_model = QLabel("No model loaded. Open a STEP, STL, OBJ or 3MF file, or drop one onto the window.")
        self.lbl_model.setObjectName("Sub")
        self.lbl_model.setWordWrap(True)
        lay.addWidget(self.lbl_model)

        # ---- printer profile
        gb = QGroupBox("PRINTER PROFILE")
        self.grp_profile = gb
        form = QFormLayout(gb)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setHorizontalSpacing(10)
        self.cmb_layer = QComboBox()
        for h in LAYER_HEIGHTS:
            self.cmb_layer.addItem(f"{h:g} mm", h)
        self.cmb_layer.setCurrentIndex(LAYER_HEIGHTS.index(0.2))
        self.cmb_layer.setToolTip("Layer height. Thinner layers allow steeper overhangs and finer detail.")
        form.addRow("Layer height", self.cmb_layer)

        self.cmb_nozzle = QComboBox()
        for n in NOZZLES:
            self.cmb_nozzle.addItem(f"{n:g} mm", n)
        self.cmb_nozzle.setCurrentIndex(NOZZLES.index(0.4))
        form.addRow("Nozzle", self.cmb_nozzle)

        lay.addWidget(gb)

        self.lbl_thresholds = QLabel("")
        self.lbl_thresholds.setObjectName("Sub")
        self.lbl_thresholds.setWordWrap(True)
        lay.addWidget(self.lbl_thresholds)

        for w in (self.cmb_layer, self.cmb_nozzle):
            w.currentIndexChanged.connect(self._emit_profile)

        # ---- rules
        gb2 = QGroupBox("DfAM CHECKS")
        self.grp_checks = gb2
        rl = QVBoxLayout(gb2)
        rl.setSpacing(2)
        # The thickness check (10) sits in the list but starts unticked and Run Simulation leaves it as set: it
        # reads every face of a part as walls and floors, which on a chunky solid shows lips and corners nobody
        # is going to thicken (Paul, 20/10 and 22/10).
        for rule in ALL_RULES:
            optional = rule.id in OPTIONAL_RULES
            row = QHBoxLayout()
            cb = QCheckBox(f"{rule.id}  {rule.title}")
            tip = rule.short if rule.implemented else rule.short + "\n\n(Coming soon)"
            if optional:
                tip += "\n\nOff by default; Run DfAM Simulation Check leaves it as you set it."
            cb.setToolTip(tip)
            cb.setEnabled(rule.implemented)
            cb.setChecked(rule.implemented and not optional)
            cb.toggled.connect(lambda on, rid=rule.id: self._on_rule_toggled(rid, on))
            status = QLabel()
            status.setFixedSize(12, 12)
            status.setPixmap(_dot(brand.LIGHT_GREY if rule.implemented else brand.TRACK))
            status.setToolTip("Not run yet" if rule.implemented else "Coming soon")
            row.addWidget(cb, 1)
            row.addWidget(status, 0, Qt.AlignmentFlag.AlignVCenter)
            rl.addLayout(row)
            self._rule_boxes[rule.id] = cb
            self._rule_status[rule.id] = status
        lay.addWidget(gb2)

        # ---- print preview (what the slicing engine is asked to slice with)
        gbp = QGroupBox("PRINT PREVIEW")
        self.grp_preview = gbp
        pf = QFormLayout(gbp)
        pf.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        pf.setHorizontalSpacing(10)
        pf.setVerticalSpacing(4)

        def spin(lo: int, hi: int, val: int, step: int = 1, suffix: str = "") -> QSpinBox:
            sb = QSpinBox()
            sb.setRange(lo, hi)
            sb.setValue(val)
            sb.setSingleStep(step)
            if suffix:
                sb.setSuffix(suffix)
            sb.setFixedWidth(84)
            sb.setKeyboardTracking(False)
            sb.valueChanged.connect(lambda _v: self.previewSettingsChanged.emit())
            return sb
        self.sp_walls = spin(1, 10, 4)
        self.sp_walls.setToolTip("Perimeter loops per layer")
        self.sp_top = spin(0, 20, 5)
        self.sp_top.setToolTip("Solid layers on top")
        self.sp_bottom = spin(0, 20, 5)
        self.sp_bottom.setToolTip("Solid layers underneath")
        self.cmb_infill = QComboBox()
        for label, key in INFILL_PATTERNS:
            self.cmb_infill.addItem(label, key)
        self.cmb_infill.setToolTip("Sparse infill pattern")
        self.cmb_infill.currentIndexChanged.connect(lambda _i: self.previewSettingsChanged.emit())
        self.sp_density = spin(0, 100, 30, 5, " %")
        self.sp_density.setToolTip("Sparse infill density")
        pf.addRow("Walls", self.sp_walls)
        pf.addRow("Top layers", self.sp_top)
        pf.addRow("Bottom layers", self.sp_bottom)
        pf.addRow("Infill", self.cmb_infill)
        pf.addRow("Density", self.sp_density)
        presets = QHBoxLayout()
        presets.setSpacing(6)
        lab = QLabel("Card:")
        lab.setObjectName("Sub")
        presets.addWidget(lab)
        for text, tip, vals in (("4 · 5 · 5 · 30%", "Strong parts: 4 walls, 5 top, 5 bottom, gyroid 30%", (4, 5, 5, "gyroid", 30)),
                                ("2 · 5 · 3 · 5%", "Quick prototypes: 2 walls, 5 top, 3 bottom, gyroid 5%", (2, 5, 3, "gyroid", 5))):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setFlat(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c, v=vals: self.set_preview_settings(PreviewSettings(*v)))
            presets.addWidget(b)
        presets.addStretch(1)
        pf.addRow(presets)
        hint = QLabel("G Code Viewer slices the part at these settings and draws the toolpaths, layer by layer.")
        hint.setWordWrap(True)
        hint.setObjectName("hint")
        pf.addRow(hint)
        lay.addWidget(gbp)

        # ---- show in viewport
        gb3 = QGroupBox("COLOUR THE MODEL BY")
        self.grp_colour = gb3
        cl = QVBoxLayout(gb3)
        self.cmb_active = QComboBox()
        self.cmb_active.addItem("Plain model", "")
        self.cmb_active.addItem("All checks (worst result per face)", "all")
        for rule in ALL_RULES:
            if rule.implemented:
                self.cmb_active.addItem(f"{rule.id}  {rule.title}", rule.id)
        self.cmb_active.setCurrentIndex(1)
        self.cmb_active.currentIndexChanged.connect(lambda _i: self.activeRuleChanged.emit(self.cmb_active.currentData()))
        cl.addWidget(self.cmb_active)
        legend = QHBoxLayout()
        for text, col in (("OK", brand.OK), ("Struggles", brand.WARN), ("Fails", brand.FAIL), ("n/a", brand.NEUTRAL)):
            d = QLabel()
            d.setPixmap(_dot(col))
            legend.addWidget(d)
            t = QLabel(text)
            t.setObjectName("Sub")
            legend.addWidget(t)
            legend.addSpacing(6)
        legend.addStretch(1)
        cl.addLayout(legend)
        lay.addWidget(gb3)

        # ---- views
        vb = QHBoxLayout()
        for label, key in (("Iso", "iso"), ("Top", "top"), ("Front", "front"), ("Right", "right"), ("Below", "under")):
            b = QPushButton(label)
            b.setObjectName("Secondary")
            b.clicked.connect(lambda _c, k=key: self.viewRequested.emit(k))
            vb.addWidget(b)
        lay.addLayout(vb)

        # ---- orientation
        gb4 = QGroupBox("ORIENTATION")
        self.grp_orient = gb4
        ol = QVBoxLayout(gb4)
        ol.setSpacing(6)
        modes = QHBoxLayout()
        self.btn_rotate = QPushButton("Rotate  (R)")
        self.btn_rotate.setObjectName("Secondary")
        self.btn_rotate.setCheckable(True)
        self.btn_rotate.setToolTip("Three rings around the part: drag a ring to turn it about that axis. Snaps to 5° on "
                                   "the ring and to 45° inside it. Releasing re-seats the part and re-runs the checks.")
        self.btn_lay = QPushButton("Lay on face  (F)")
        self.btn_lay.setObjectName("Secondary")
        self.btn_lay.setCheckable(True)
        self.btn_lay.setToolTip("Shows the flat faces of the part. Click one to put it on the build plate.")
        self.btn_rotate.toggled.connect(lambda on: self._mode_toggled("rotate", on))
        self.btn_lay.toggled.connect(lambda on: self._mode_toggled("lay", on))
        modes.addWidget(self.btn_rotate, 1)
        modes.addWidget(self.btn_lay, 1)
        ol.addLayout(modes)
        top = QHBoxLayout()
        self.lbl_step = QLabel("Step buttons")
        self.lbl_step.setObjectName("Sub")
        top.addWidget(self.lbl_step, 1)
        self.cmb_step = QComboBox()
        for d in ROTATE_STEPS:
            self.cmb_step.addItem(f"{d:g}°", d)
        self.cmb_step.setToolTip("Step for the axis buttons below.")
        self.cmb_step.setMinimumWidth(64)
        top.addWidget(self.cmb_step, 0)
        ol.addLayout(top)
        grid = QGridLayout()
        grid.setSpacing(4)
        for col, axis in enumerate("xyz"):
            for row, sign in enumerate((1.0, -1.0)):
                b = QPushButton(f"{axis.upper()} {'+' if sign > 0 else '-'}")
                b.setObjectName("Secondary")
                b.setToolTip(f"Rotate the part about its {axis.upper()} axis by {'+' if sign > 0 else '-'}step.")
                b.clicked.connect(lambda _c, a=axis, sg=sign: self.rotateRequested.emit(a, sg * float(self.cmb_step.currentData())))
                grid.addWidget(b, row, col)
        ol.addLayout(grid)
        bottom = QHBoxLayout()
        self.btn_auto = QPushButton("Auto-orient for printing")
        self.btn_auto.setToolTip("Rotate the part into the orientation rule 09 scores best (least support, then lowest).")
        self.btn_auto.clicked.connect(self.autoOrientRequested.emit)
        bottom.addWidget(self.btn_auto, 1)
        self.btn_reset = QPushButton("Reset")
        self.btn_reset.setObjectName("Secondary")
        self.btn_reset.setToolTip("Back to the orientation the file was loaded in.")
        self.btn_reset.clicked.connect(self.resetOrientationRequested.emit)
        bottom.addWidget(self.btn_reset, 0)
        ol.addLayout(bottom)
        self.chk_wireframe = QCheckBox("Wireframe")
        self.chk_wireframe.setToolTip("Draw the model as its triangle edges, still coloured by the checks.")
        self.chk_wireframe.toggled.connect(self.wireframeToggled.emit)
        ol.addWidget(self.chk_wireframe)
        lay.addWidget(gb4)

        lay.addStretch(1)

        # ---- findings (bottom pane)
        h = QLabel("FINDINGS")
        h.setObjectName("Heading")
        fl.addWidget(h)
        self.lbl_summary = QLabel("Run a check to see results.")
        self.lbl_summary.setObjectName("Sub")
        self.lbl_summary.setWordWrap(True)
        fl.addWidget(self.lbl_summary)
        self.lst = QListWidget()
        self.lst.setMinimumHeight(120)
        self.lst.setWordWrap(True)
        self.lst.setResizeMode(QListView.ResizeMode.Adjust)
        self.lst.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lst.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.lst.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.lst.currentItemChanged.connect(self._on_item)
        fl.addWidget(self.lst, 1)
        self.btn_apply = QPushButton("Apply this orientation")
        self.btn_apply.setToolTip("Rotate the model as suggested, re-seat it on the plate and re-run every check.")
        self.btn_apply.setVisible(False)
        self.btn_apply.clicked.connect(self._apply_clicked)
        fl.addWidget(self.btn_apply)

        # The action stack (Paul, 09/12/2026): Run DfAM Simulation Check on top, Scan and Fix under it, then
        # G Code Viewer beside Export As.
        # Run: every check on, run, colour by all. Also the way out of a hold: a file opened with "Position the part
        # first" (big parts rotate slowly while every move re-runs the checks) runs no check until this is pressed.
        self.btn_run = QPushButton("Run DfAM Simulation Check")
        self.btn_run.setToolTip("Switch every check on, run them all, and colour the model by the worst result per face. "
                                "While the checks are held (you chose to position the part first) nothing runs until "
                                "you press this.")
        self.btn_run.setMinimumHeight(36)
        self.btn_run.clicked.connect(self.runRequested.emit)
        fl.addWidget(self.btn_run)

        # Scan and Fix: only for a STEP model (the fixes edit the B-rep solid; meshes have no faces to edit)
        self.btn_fix = QPushButton("Scan and Fix")
        self.btn_fix.setToolTip("Walk through every flagged hole and cut a fix into the model, with a preview of each "
                                "option. STEP files only.")
        self.btn_fix.setMinimumHeight(36)
        self.btn_fix.setVisible(False)
        self.btn_fix.clicked.connect(self.scanFixRequested.emit)
        fl.addWidget(self.btn_fix)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.btn_preview = QPushButton("G Code Viewer")
        self.btn_preview.setToolTip("Slice the part at the Print preview settings and draw the toolpaths (F7).")
        self.btn_preview.setMinimumHeight(36)
        self.btn_preview.clicked.connect(self.previewRequested.emit)
        actions.addWidget(self.btn_preview, 1)
        # Export As: a menu. The DfAM overview document (the report), the drawing sheet, or the model as it sits.
        self.btn_export = QPushButton("Export As")
        self.btn_export.setIcon(_export_icon())
        self.btn_export.setIconSize(self.btn_export.iconSize() * 1.3)
        self.btn_export.setMinimumHeight(36)
        self.btn_export.setToolTip("The DfAM overview document (PDF or HTML), a schematics PDF (a drawing sheet), or "
                                   "the model as STEP, STL, OBJ or 3MF.")
        self.menu_export = QMenu(self.btn_export)
        self.act_overview = self.menu_export.addAction("DfAM Overview Document...")
        self.act_overview.triggered.connect(self.exportRequested.emit)
        self.act_schematic = self.menu_export.addAction("Create Schematics PDF...")
        self.act_schematic.triggered.connect(self.schematicRequested.emit)
        self.menu_download = self.menu_export.addMenu("Export Model As..")       # Paul's name, as in the File menu
        self.act_download: dict[str, object] = {}
        for fmt, label in (("step", "STEP..."), ("stl", "STL..."), ("obj", "OBJ..."), ("3mf", "3MF...")):
            act = self.menu_download.addAction(label)
            act.triggered.connect(lambda _c=False, f=fmt: self.downloadRequested.emit(f))
            self.act_download[fmt] = act
        self.act_download["step"].setEnabled(False)
        self.btn_export.setMenu(self.menu_export)
        actions.addWidget(self.btn_export, 1)
        fl.addLayout(actions)

        credit = QLabel("LayerWise  |  CDG 3D TECH  |  designed by Paul Sharman")
        credit.setObjectName("Sub")
        fl.addWidget(credit)

        self._emit_profile()

    # ---- theme -----------------------------------------------------------------------------
    def apply_theme(self) -> None:
        """Logo and toggle icon for the current brand theme (called again after a switch)."""
        if brand.LOGO_PATH.exists():
            pm = QPixmap(str(brand.LOGO_PATH)).scaledToWidth(240, Qt.TransformationMode.SmoothTransformation)
            self.logo.setPixmap(pm)
        dark = brand.CURRENT == "dark"
        self.btn_theme.setIcon(_theme_icon(dark, brand.HEADING))
        self.btn_theme.setIconSize(self.btn_theme.size() * 0.75)
        self.btn_theme.setToolTip("Switch to the light theme" if dark else "Switch to the dark theme")
        for rid, status in self._rule_status.items():
            if status.toolTip() in ("Not run yet", "Switched off", "Coming soon"):
                status.setPixmap(_dot(brand.LIGHT_GREY if self._rule_boxes[rid].isEnabled() else brand.TRACK))

    # ---- profile ---------------------------------------------------------------------------
    def profile(self) -> PrinterProfile:
        return PrinterProfile(
            name=f"{float(self.cmb_nozzle.currentData()):g} mm nozzle, {float(self.cmb_layer.currentData()):g} mm layers",
            nozzle_mm=float(self.cmb_nozzle.currentData()),
            layer_height_mm=float(self.cmb_layer.currentData()),
            line_width_mm=round(float(self.cmb_nozzle.currentData()) * LINE_WIDTH_FACTOR, 2),
        )

    def preview_settings(self) -> PreviewSettings:
        return PreviewSettings(walls=self.sp_walls.value(), top_layers=self.sp_top.value(),
                               bottom_layers=self.sp_bottom.value(), infill_pattern=str(self.cmb_infill.currentData()),
                               infill_density=self.sp_density.value())

    def set_preview_settings(self, ps: PreviewSettings) -> None:
        widgets = (self.sp_walls, self.sp_top, self.sp_bottom, self.cmb_infill, self.sp_density)
        for w in widgets:
            w.blockSignals(True)
        self.sp_walls.setValue(int(ps.walls))
        self.sp_top.setValue(int(ps.top_layers))
        self.sp_bottom.setValue(int(ps.bottom_layers))
        idx = self.cmb_infill.findData(ps.infill_pattern)
        self.cmb_infill.setCurrentIndex(idx if idx >= 0 else 0)
        self.sp_density.setValue(int(ps.infill_density))
        for w in widgets:
            w.blockSignals(False)
        self.previewSettingsChanged.emit()

    def _emit_profile(self, *_args) -> None:
        if self._updating:
            return
        p = self.profile()
        from layerwise.rules.r01_overhang import thresholds
        safe, limit = thresholds(p)
        self.lbl_thresholds.setText(
            f"At {p.layer_label} layers from a {p.nozzle_mm:g} mm nozzle ({p.line_width_mm:.2f} mm lines): overhangs are "
            f"clean to {safe:.0f}°, rough to {limit:.0f}°, and fail beyond that.")
        self.profileChanged.emit(p)

    # ---- rules -----------------------------------------------------------------------------
    def _on_rule_toggled(self, rid: str, on: bool) -> None:
        self.ruleToggled.emit(rid, on)

    def enable_all_rules(self) -> None:
        """Tick every implemented DfAM check without firing a re-run per tick (the opt-in ones stay as set)."""
        for rid, cb in self._rule_boxes.items():
            if rid in OPTIONAL_RULES:
                continue
            if cb.isEnabled() and not cb.isChecked():
                cb.blockSignals(True)
                cb.setChecked(True)
                cb.blockSignals(False)

    def select_all_checks(self) -> None:
        """Colour the model by: All checks, without emitting activeRuleChanged."""
        idx = self.cmb_active.findData("all")
        if idx >= 0 and self.cmb_active.currentIndex() != idx:
            self.cmb_active.blockSignals(True)
            self.cmb_active.setCurrentIndex(idx)
            self.cmb_active.blockSignals(False)

    def enabled_rules(self) -> list[str]:
        return [rid for rid, cb in self._rule_boxes.items() if cb.isEnabled() and cb.isChecked()]

    def active_rule(self) -> str:
        return self.cmb_active.currentData() or ""

    def set_fixable(self, on: bool) -> None:
        """Show the Scan and Fix button and allow Download as STEP (a STEP model is loaded)."""
        self.btn_fix.setVisible(on)
        self.act_download["step"].setEnabled(on)

    def set_model_text(self, text: str) -> None:
        self.lbl_model.setText(text)

    def set_mode(self, mode: str) -> None:
        """"" / "rotate" / "lay": sets the toggle buttons without emitting twice."""
        for btn, name in ((self.btn_rotate, "rotate"), (self.btn_lay, "lay")):
            btn.blockSignals(True)
            btn.setChecked(mode == name)
            btn.blockSignals(False)
        self.modeChanged.emit(mode)

    def _mode_toggled(self, name: str, on: bool) -> None:
        self.set_mode(name if on else "")

    def set_held(self, on: bool) -> None:
        """The checks are held (the part is being positioned first): grey dots, an empty list that says so, and the
        Run DfAM Simulation Check button marked as the way out."""
        self._held = on
        self.btn_run.setProperty("held", on)
        self.btn_run.style().unpolish(self.btn_run)
        self.btn_run.style().polish(self.btn_run)
        if on:
            self._results = {}
            self._combined = None
            for rid, status in self._rule_status.items():
                status.setPixmap(_dot(brand.LIGHT_GREY))
                status.setToolTip("Held until you press Run DfAM Simulation Check")
            self._refresh_list()

    def set_results(self, results: dict[str, RuleResult], combined: RuleResult | None = None) -> None:
        self._results = results
        self._combined = combined
        for rid, status in self._rule_status.items():
            r = results.get(rid)
            if r is None:
                if self._rule_boxes[rid].isEnabled():
                    status.setPixmap(_dot(brand.LIGHT_GREY))
                    status.setToolTip("Switched off")
                continue
            status.setPixmap(_dot(SEVERITY_COLOUR[r.worst]))
            status.setToolTip(r.summary)
        self._refresh_list()

    def set_result(self, rid: str, r: RuleResult) -> None:
        """One check's dot, as soon as that check has finished (the list and the rest follow with set_results)."""
        status = self._rule_status.get(rid)
        if status is not None and r is not None:
            status.setPixmap(_dot(SEVERITY_COLOUR[r.worst]))
            status.setToolTip(r.summary)

    def _refresh_list(self) -> None:
        self.lst.blockSignals(True)
        self.lst.clear()
        self.lst.blockSignals(False)
        self.btn_apply.setVisible(False)
        rid = self.active_rule()
        r = self._combined if rid == "all" else (self._results.get(rid) if rid else None)
        if r is None:
            if self._results:
                self.lbl_summary.setText("Pick a check above to list its findings.")
            elif getattr(self, "_held", False):
                self.lbl_summary.setText("Checks are held: position the part, then press Run DfAM Simulation Check.")
            else:
                self.lbl_summary.setText("Run a check to see results.")
            return
        self.lbl_summary.setText(r.summary)
        for f in r.findings:
            it = QListWidgetItem(_dot(SEVERITY_COLOUR[f.severity]), f"{f.title}\n{f.detail}")
            it.setData(Qt.ItemDataRole.UserRole, f)
            it.setToolTip(f.detail)
            self.lst.addItem(it)
        if not r.findings:
            it = QListWidgetItem(_dot(brand.OK), "Nothing to report for this check.")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.lst.addItem(it)

    def _on_item(self, cur: QListWidgetItem | None, _prev) -> None:
        f = cur.data(Qt.ItemDataRole.UserRole) if cur is not None else None
        self.btn_apply.setVisible(isinstance(f, Finding) and "rotation" in f.extra)
        if isinstance(f, Finding):
            self.findingSelected.emit(f)

    def _apply_clicked(self) -> None:
        cur = self.lst.currentItem()
        f = cur.data(Qt.ItemDataRole.UserRole) if cur is not None else None
        if isinstance(f, Finding) and "rotation" in f.extra:
            self.applyOrientation.emit(f.extra["rotation"])
