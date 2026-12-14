"""The panel that floats bottom-left of the viewport while Compare is on.

0.6.13 had two buttons here, Original and Fixed, and a faint tint for what changed. Paul, 14/12/2026: "It would be
good if we can do side by side comparison or an overlay that you can toggle on and off and see the changes. Maybe
with a wireframe or a hard colour changed parts? ... look at how other industry software does comparison". They
agree with each other more than they differ: SolidWorks' Compare Geometry shows the common volume, the material
added and the material removed each in a colour of its own, each with a Hide / Show; Autodesk's viewer opens on an
overlay with added green, removed red, and has Side by Side beside it; NX's Compare Body puts the two bodies in
windows of their own next to an overlay. So that is what this is:

  Overlay / Side by side   one model with the changes coloured on it, or the original and the fixed model next to
                           each other, turning together
  Original / Fixed         which of the two the overlay draws solid (O flips it)
  Added, Removed           green and red, hard colours, each with a tick to hide it
  See-through              everything that did NOT change drawn faint, so a change behind a wall shows
  Wireframe                the other model's edges drawn over this one
  Change n of N            walks the camera from one changed place to the next

The panel holds no model: it reports what was asked for and the window redraws.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QWidget)

from layerwise import brand
from layerwise.compare import ADDED, REMOVED
from layerwise.ui.preview_overlay import _swatch



class CompareBar(QFrame):
    modeChanged = Signal(str)          # "original" or "fixed"
    layoutChanged = Signal(str)        # "overlay" or "side"
    optionsChanged = Signal()          # a tick box: read options()
    stepRequested = Signal(int)        # -1 / +1: the previous or the next changed place
    closeRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PreviewPanel")
        grid = QGridLayout(self)
        grid.setContentsMargins(10, 8, 10, 8)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        title = QLabel("Compare with the original")
        title.setObjectName("Sub")
        grid.addWidget(title, 0, 0, 1, 2)

        def pair(names, signal, tips):
            group = QButtonGroup(self)
            group.setExclusive(True)
            row = QHBoxLayout()
            row.setSpacing(4)
            out = {}
            for (key, text), tip in zip(names, tips):
                b = QPushButton(text)
                b.setCheckable(True)
                b.setObjectName("Secondary")
                b.setToolTip(tip)
                b.clicked.connect(lambda _c=False, k=key: signal.emit(k))
                group.addButton(b)
                row.addWidget(b)
                out[key] = b
            return row, out

        row, self._layout_btn = pair(
            (("overlay", "Overlay"), ("side", "Side by side")), self.layoutChanged,
            ("One model, with what the fixes changed coloured on it",
             "The original on the left and the fixed model on the right, turning together"))
        grid.addLayout(row, 1, 0, 1, 2)
        row, self._mode_btn = pair(
            (("original", "Original"), ("fixed", "Fixed")), self.modeChanged,
            ("The part as it was opened, with what the fixes took away in red and what they add shown over it (O)",
             "The part as it stands, with what the fixes added in green and what they took away shown over it "
             "(O flips between the two)"))
        self.btn_original, self.btn_fixed = self._mode_btn["original"], self._mode_btn["fixed"]
        grid.addLayout(row, 2, 0, 1, 2)

        self._sw_added, self._sw_removed = QLabel(), QLabel()
        self.chk_added = QCheckBox("Added by the fixes")
        self.chk_removed = QCheckBox("Removed by the fixes")
        self.chk_xray = QCheckBox("See-through: fade what did not change")
        self.chk_wire = QCheckBox("Wireframe of the other model")
        self.chk_added.setChecked(True)
        self.chk_removed.setChecked(True)
        self.chk_xray.setToolTip("Draw everything the fixes left alone faintly, so a change behind a wall shows")
        self.chk_wire.setToolTip("Draw the edges of the model that is not shown solid over the one that is")
        grid.addWidget(self._sw_added, 3, 0)
        grid.addWidget(self.chk_added, 3, 1)
        grid.addWidget(self._sw_removed, 4, 0)
        grid.addWidget(self.chk_removed, 4, 1)
        grid.addWidget(self.chk_xray, 5, 0, 1, 2)
        grid.addWidget(self.chk_wire, 6, 0, 1, 2)
        for c in (self.chk_added, self.chk_removed, self.chk_xray, self.chk_wire):
            c.toggled.connect(lambda _on: self.optionsChanged.emit())
        grid.setColumnStretch(1, 1)

        nav = QHBoxLayout()
        nav.setSpacing(4)
        self.btn_prev = QPushButton("◀")
        self.btn_next = QPushButton("▶")
        self.lbl_place = QLabel("")
        for b, step, tip in ((self.btn_prev, -1, "Fly to the previous place the fixes changed"),
                             (self.btn_next, 1, "Fly to the next place the fixes changed")):
            b.setObjectName("Secondary")
            b.setFixedWidth(34)
            b.setToolTip(tip)
            b.clicked.connect(lambda _c=False, s=step: self.stepRequested.emit(s))
        nav.addWidget(self.btn_prev)
        nav.addWidget(self.lbl_place, 1)
        nav.addWidget(self.btn_next)
        grid.addLayout(nav, 7, 0, 1, 2)

        self.lbl_summary = QLabel("")
        self.lbl_summary.setWordWrap(True)
        self.lbl_summary.setMaximumWidth(300)
        grid.addWidget(self.lbl_summary, 8, 0, 1, 2)
        self.btn_close = QPushButton("Back to checks")
        self.btn_close.setToolTip("Leave Compare and colour the model by the checks again (Esc)")
        self.btn_close.clicked.connect(self.closeRequested.emit)
        grid.addWidget(self.btn_close, 9, 0, 1, 2)
        self.apply_theme()

    def apply_theme(self) -> None:
        self.setStyleSheet(brand.STYLESHEET)
        self._sw_added.setPixmap(_swatch(ADDED))
        self._sw_removed.setPixmap(_swatch(REMOVED))

    def options(self) -> dict[str, bool]:
        return {"added": self.chk_added.isChecked(), "removed": self.chk_removed.isChecked(),
                "xray": self.chk_xray.isChecked(), "wire": self.chk_wire.isChecked()}

    def set_state(self, mode: str, summary: str, layout: str = "overlay") -> None:
        self._mode_btn["original" if mode == "original" else "fixed"].setChecked(True)
        self._layout_btn["side" if layout == "side" else "overlay"].setChecked(True)
        side = layout == "side"
        for b in self._mode_btn.values():
            b.setEnabled(not side)                 # side by side shows both
        self.chk_wire.setEnabled(not side)
        self.lbl_summary.setText(summary)
        self.adjustSize()

    def set_place(self, index: int, total: int) -> None:
        """Which changed place the camera is on (index -1: none yet)."""
        for b in (self.btn_prev, self.btn_next):
            b.setEnabled(total > 0)
        if total <= 0:
            self.lbl_place.setText("")
        elif index < 0:
            self.lbl_place.setText(f"{total} place{'s' if total != 1 else ''} changed")
        else:
            self.lbl_place.setText(f"Change {index + 1} of {total}")
        self.adjustSize()
