"""The small panel that floats bottom-left of the viewport while Compare is on: Original or Fixed, what the
colours mean, how much changed, and the way back to the checks."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QWidget

from layerwise import brand
from layerwise.ui.preview_overlay import _swatch


class CompareBar(QFrame):
    modeChanged = Signal(str)          # "original" or "fixed"
    closeRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PreviewPanel")
        grid = QGridLayout(self)
        grid.setContentsMargins(10, 8, 10, 8)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        title = QLabel("Compare with the original")
        title.setObjectName("Sub")
        grid.addWidget(title, 0, 0, 1, 2)
        self.btn_original = QPushButton("Original")
        self.btn_fixed = QPushButton("Fixed")
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        row = QHBoxLayout()
        row.setSpacing(4)
        for name, b in (("original", self.btn_original), ("fixed", self.btn_fixed)):
            b.setCheckable(True)
            b.setObjectName("Secondary")
            b.clicked.connect(lambda _c=False, n=name: self.modeChanged.emit(n))
            self._group.addButton(b)
            row.addWidget(b)
        self.btn_original.setToolTip("The part as it was opened, with what the fixes add shown faintly over it (O)")
        self.btn_fixed.setToolTip("The part as it stands, with the new faces in blue and anything cut away shown "
                                  "faintly in red (O flips between the two)")
        grid.addLayout(row, 1, 0, 1, 2)
        self.key_added = QLabel("Added by the fixes")
        self.key_removed = QLabel("Removed by the fixes")
        self._sw_added, self._sw_removed = QLabel(), QLabel()
        grid.addWidget(self._sw_added, 2, 0)
        grid.addWidget(self.key_added, 2, 1)
        grid.addWidget(self._sw_removed, 3, 0)
        grid.addWidget(self.key_removed, 3, 1)
        grid.setColumnStretch(1, 1)
        self.lbl_summary = QLabel("")
        self.lbl_summary.setWordWrap(True)
        self.lbl_summary.setMaximumWidth(300)
        grid.addWidget(self.lbl_summary, 4, 0, 1, 2)
        self.btn_close = QPushButton("Back to checks")
        self.btn_close.setToolTip("Leave Compare and colour the model by the checks again (Esc)")
        self.btn_close.clicked.connect(self.closeRequested.emit)
        grid.addWidget(self.btn_close, 5, 0, 1, 2)
        self.apply_theme()

    def apply_theme(self) -> None:
        self.setStyleSheet(brand.STYLESHEET)
        self._sw_added.setPixmap(_swatch(brand.SKY))
        self._sw_removed.setPixmap(_swatch(brand.FAIL))

    def set_state(self, mode: str, summary: str) -> None:
        (self.btn_original if mode == "original" else self.btn_fixed).setChecked(True)
        self.lbl_summary.setText(summary)
        self.adjustSize()
