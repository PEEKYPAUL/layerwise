"""The small transform panel that floats at the top-left of the viewport while the rotate gizmo is on.

Follows OrcaSlicer's object manipulation panel: world coordinates, Rotate (relative) which applies the
typed amount and clears, Rotate (absolute) which shows the rotation from the as-loaded pose and lets you
type a target, a reset arrow per row, the current size, and Done.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QToolButton, QWidget

from layerwise import brand

AXIS_COLOURS = ("#C8322D", "#2E8B57", "#2B5FD9")


class TransformPanel(QFrame):
    rotateRelative = Signal(str, float)        # axis "x"/"y"/"z", degrees
    rotateAbsolute = Signal(float, float, float)
    resetAbsolute = Signal()
    done = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TransformPanel")
        self.setStyleSheet(f"""
            QFrame#TransformPanel {{ background: rgba(255, 255, 255, 235); border: 1px solid {brand.TRACK}; border-radius: 6px; }}
            QLabel {{ background: transparent; }}
            QToolButton {{ border: none; color: {brand.BLUE}; font-size: 14pt; background: transparent; }}
            QToolButton:hover {{ color: {brand.NAVY}; }}
        """)
        self._updating = False
        g = QGridLayout(self)
        g.setContentsMargins(12, 8, 12, 8)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(4)

        head = QLabel("World coordinates")
        head.setObjectName("Sub")
        g.addWidget(head, 0, 0)
        for col, (name, colour) in enumerate(zip("XYZ", AXIS_COLOURS), start=1):
            lab = QLabel(name)
            lab.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            lab.setStyleSheet(f"color: {colour}; font-weight: 700; background: transparent;")
            g.addWidget(lab, 0, col)

        self.rel: list[QDoubleSpinBox] = []
        self.abs: list[QDoubleSpinBox] = []
        for row, (label, boxes) in enumerate((("Rotate (relative)", self.rel), ("Rotate (absolute)", self.abs)), start=1):
            g.addWidget(QLabel(label), row, 0)
            for col in range(3):
                sb = QDoubleSpinBox()
                sb.setRange(-3600.0, 3600.0)
                sb.setDecimals(2)
                sb.setSingleStep(5.0)
                sb.setKeyboardTracking(False)
                sb.setFixedWidth(84)
                sb.setAlignment(Qt.AlignmentFlag.AlignRight)
                boxes.append(sb)
                g.addWidget(sb, row, col + 1)
            g.addWidget(QLabel("°"), row, 4)
            reset = QToolButton()
            reset.setText("↺")
            reset.setToolTip("Clear the fields" if row == 1 else "Back to the orientation the file was loaded in")
            reset.setCursor(Qt.CursorShape.PointingHandCursor)
            reset.clicked.connect(self._clear_relative if row == 1 else self.resetAbsolute.emit)
            g.addWidget(reset, row, 5)

        for i, sb in enumerate(self.rel):
            sb.editingFinished.connect(lambda i=i: self._relative_edited(i))
        for sb in self.abs:
            sb.editingFinished.connect(self._absolute_edited)

        g.addWidget(QLabel("Size"), 3, 0)
        self.size_labels: list[QLabel] = []
        for col in range(3):
            lab = QLabel("0.0")
            lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.size_labels.append(lab)
            g.addWidget(lab, 3, col + 1)
        g.addWidget(QLabel("mm"), 3, 4)

        foot = QHBoxLayout()
        foot.addStretch(1)
        self.btn_done = QPushButton("Done")
        self.btn_done.setObjectName("Secondary")
        self.btn_done.setToolTip("Leave rotate mode")
        self.btn_done.clicked.connect(self.done.emit)
        foot.addWidget(self.btn_done)
        g.addLayout(foot, 4, 0, 1, 6)
        self.adjustSize()

    # ---- values ---------------------------------------------------------------------------------
    def set_absolute(self, x: float, y: float, z: float) -> None:
        self._updating = True
        try:
            for sb, v in zip(self.abs, (x, y, z)):
                if not sb.hasFocus():
                    sb.setValue(float(v))
        finally:
            self._updating = False

    def set_size(self, x: float, y: float, z: float) -> None:
        for lab, v in zip(self.size_labels, (x, y, z)):
            lab.setText(f"{float(v):.1f}")

    def _clear_relative(self) -> None:
        for sb in self.rel:
            sb.setValue(0.0)

    def _relative_edited(self, i: int) -> None:
        if self._updating:
            return
        v = float(self.rel[i].value())
        if abs(v) < 1e-9:
            return
        self.rel[i].setValue(0.0)
        self.rotateRelative.emit("xyz"[i], v)

    def _absolute_edited(self) -> None:
        if self._updating:
            return
        self.rotateAbsolute.emit(*(float(sb.value()) for sb in self.abs))
