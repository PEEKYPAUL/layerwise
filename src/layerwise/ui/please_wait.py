"""The please-wait box shown while the fix engine works (Paul, 29/10/2026: "a box ... giving you a progress bar
on the fix instead of the screen just freezing with a spinning icon on the mouse").

The kernel gives no progress of its own, so the bar shows the stages (start, send, kernel, hand back) and keeps
animating between them, with the elapsed time and a Cancel button that kills the worker. It is a plain modal
dialog driven by whoever calls `tick()`; it never runs its own event loop beyond processEvents.

Apply to all N similar keeps ONE box up for the whole run (Paul, 08/12/2026: "the popup box does 1 fix then
closes and pops up again"): `set_count(done, total)` turns the bar into the run's own progress, "3 of 16", with
each fix's stages creeping along inside its own slice of it, and the words say how many are done and left.
"""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from layerwise import brand

STAGES = ["Starting", "Sending", "Working in the kernel", "Loading", "Handing", "Done"]


class PleaseWait(QDialog):
    """Frameless and fixed: no title bar to drag it by, no edges to resize it with, and it sits in the middle of
    the viewport (or of `anchor`, if given) until the work is done (Paul, 29/10/2026)."""

    def __init__(self, parent: QWidget | None, what: str, anchor: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Please wait")
        self.setModal(True)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("pleaseWait")
        self.setStyleSheet(f"QDialog#pleaseWait {{ background: {brand.PANEL}; border: 1px solid {brand.LIGHT_GREY}; border-radius: 8px; }}")
        self.setFixedWidth(440)
        self._anchor = anchor if anchor is not None else parent
        self.cancelled = False
        self._t0 = time.perf_counter()
        self._last_paint = 0.0
        self._stage = ""
        self._what = what
        self._count: tuple[int, int] | None = None       # (done, total) for a run of fixes
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(8)
        self.lbl_title = QLabel("Please wait")
        self.lbl_title.setStyleSheet("font-weight: 600; font-size: 14px;")
        self.lbl_what = QLabel(what)
        self.lbl_what.setWordWrap(True)
        self.lbl_stage = QLabel("")
        self.lbl_stage.setStyleSheet(f"color: {brand.GREY};")
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.lbl_time = QLabel("")
        self.lbl_time.setStyleSheet(f"color: {brand.GREY};")
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self._cancel)
        for w in (self.lbl_title, self.lbl_what, self.lbl_stage, self.bar, self.lbl_time):
            lay.addWidget(w)
        lay.addWidget(self.btn_cancel, alignment=Qt.AlignmentFlag.AlignRight)

    def _cancel(self) -> None:
        self.cancelled = True
        self.btn_cancel.setEnabled(False)
        self.lbl_stage.setText("Cancelling...")

    def set_count(self, done: int, total: int) -> None:
        """A run of fixes: the words and the bar follow the count, the stages creep within the current slice."""
        self._count = (done, max(total, 1))
        left = total - done
        self.lbl_what.setText(f"{self._what}: {done} of {total} done, {left} to go" if left
                              else f"{self._what}: all {total} done")
        self.bar.setTextVisible(True)
        self.bar.setFormat(f"{done} / {total}")
        self._stage = ""
        self._base = 0
        self._paint_bar(0)

    def _paint_bar(self, within: int) -> None:
        """`within` is 0 to 100 through the current fix's stages."""
        if self._count is None:
            self.bar.setValue(min(98, within))
            return
        done, total = self._count
        self.bar.setValue(min(99, int(100 * done / total + within / total)))

    def tick(self, stage: str) -> bool:
        """Called every few tens of milliseconds by the engine: refresh the box, pump events, report cancel."""
        now = time.perf_counter()
        if stage != self._stage:
            self._stage = stage
            self.lbl_stage.setText(stage)
            idx = next((i for i, s in enumerate(STAGES) if stage.startswith(s)), 2)
            self._base = int(100 * idx / (len(STAGES) - 1))
        elapsed = now - self._t0
        # Creep along within the stage so it is visibly alive, never reaching the next stage's mark
        base = getattr(self, "_base", 0)
        span = int(100 / (len(STAGES) - 1))
        creep = min(span - 2, int(span * (1 - 2.718 ** (-elapsed / 4.0))))
        self._paint_bar(base + creep)
        if now - self._last_paint > 0.1:
            self.lbl_time.setText(f"{elapsed:.0f} s" if elapsed >= 1 else "")
            self._last_paint = now
        if not self.isVisible():
            self.adjustSize()
            self.setFixedSize(self.size())
            if self._anchor is not None:
                g = self._anchor.geometry()
                centre = self._anchor.mapToGlobal(g.center() - g.topLeft())
                self.move(centre.x() - self.width() // 2, centre.y() - self.height() // 2)
            self.show()
        QApplication.processEvents()
        return not self.cancelled

    def done_ok(self) -> None:
        self.bar.setValue(100)
        QApplication.processEvents()
        self.accept()
