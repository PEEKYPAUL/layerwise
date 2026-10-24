"""The hover tip: a small floating panel over the viewport that names every check that struggles or fails on
the face under the cursor, with the matching panel from Paul's DFAM Cheat Sheet and its one-line rule.

It is a plain Qt child of the viewport (like the transform panel and the layer slider), moved to the cursor by
the viewport's VTK mouse-move observer, and transparent to the mouse so it never gets in the way of a pick.
The pictures are assets/cheatsheet/rule_NN.png, cut from the sheet by tools/make_cheatsheet.py; the captions
below are the sheet's own words, so the tip reads as the sheet does. Paul asked for the pictures on 22/10/2026.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from layerwise import brand
from layerwise.rules import Severity

PICTURE_WIDTH = 450          # logical px (Paul 22/10: the first cut at 340 was too small to read); the PNGs are 720 wide
OFFSET = (16, 18)            # from the cursor, as the old text tip

CAPTIONS: dict[str, str] = {
    "01": "0 to 45°: easy, no support. 45 to 60°: will struggle. 60°+: will fail without support.",
    "02": "Anchored both ends, the line is pulled taut and bridges cleanly. Anchored one end, nothing pulls against it and the line falls.",
    "03": "A 45° chamfer under the overhang prints clean with no support. A fillet in the same place needs support and is scarred when it is removed.",
    "04": "Internal fillets where walls meet spread load and print clean. A 0.4 mm chamfer or fillet edge break prints support-free and feels finished.",
    "05": "Draft carried over from moulding gives tapered fits and banded walls. Modelled for printing, walls at 90° give crisp faces and true dimensions.",
    "06": "Circle: the crown sags. Teardrop with a 45° apex, or a diamond: fully self-supporting.",
    "07": "Step 1 bridges one way, step 2 bridges the other way. Two 0.2 mm layers and the hole lands on solid material. Zero support.",
    "08": "Automatic supports fill every recess: trapped, scarred, slow. Place them yourself, only where needed, with a 0.2 mm breakaway gap.",
    "09": "Printed upright, the layers run across the load and peel apart at the corner. Printed on its back, every layer is the complete shape.",
    "10": "Strong parts: 4 walls, 5 top, 5 bottom, 30% gyroid. Quick prototypes: 2 walls, 5 top, 3 bottom, 5% gyroid.",
}

SEVERITY_WORD = {int(Severity.FAIL): ("FAILS", "#E8604C"), int(Severity.WARN): ("STRUGGLES", "#F0B13A"),
                 int(Severity.SUPPORT): ("NEEDS SUPPORT", "#B9C0CC")}


class HoverTip(QFrame):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("HoverTip")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet(
            "#HoverTip { background: rgba(41, 46, 56, 240); border: 1px solid #4A5366; border-radius: 6px; }"
            "#HoverTip QLabel { color: #F2F4F8; background: transparent; }"
            "#HoverTip QLabel#Caption { color: #B9C0CC; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 9)
        lay.setSpacing(6)
        self.pic = QLabel()
        self.pic.setScaledContents(False)
        self.caption = QLabel()
        self.caption.setObjectName("Caption")
        self.caption.setWordWrap(True)
        self.caption.setFixedWidth(PICTURE_WIDTH)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.RichText)
        for w in (self.pic, self.caption, self.text):
            lay.addWidget(w)
        self._pix: dict[str, QPixmap | None] = {}
        self._rule: str | None = None
        self.hide()

    # ---- content
    def _pixmap(self, rid: str) -> QPixmap | None:
        if rid not in self._pix:
            p = brand.ASSETS / "cheatsheet" / f"rule_{rid}.png"
            pm = QPixmap(str(p)) if p.is_file() else QPixmap()
            if pm.isNull():
                self._pix[rid] = None
            else:
                pm = pm.scaledToWidth(PICTURE_WIDTH * 2, Qt.TransformationMode.SmoothTransformation)
                pm.setDevicePixelRatio(2.0)
                self._pix[rid] = pm
        return self._pix[rid]

    def set_entries(self, entries: list[tuple[str, str, int, str]]) -> None:
        """entries: (rule id, rule title, severity, finding title) for every check that has something to say
        about the face. The picture and caption follow the first entry (rules are listed in order, so that is
        the lowest-numbered check), with a failing check preferred over a struggling one."""
        pictured = next((e for e in entries if e[2] == int(Severity.FAIL)), entries[0])
        rid = pictured[0]
        if rid != self._rule:
            self._rule = rid
            pm = self._pixmap(rid)
            self.pic.setVisible(pm is not None)
            if pm is not None:
                self.pic.setPixmap(pm)
            cap = CAPTIONS.get(rid, "")
            self.caption.setVisible(bool(cap))
            self.caption.setText(cap)
        lines = []
        for r, title, sev, finding in entries:
            word, colour = SEVERITY_WORD.get(sev, ("", "#FFFFFF"))
            line = f"<b>{r}&nbsp; {title}</b>&nbsp; <span style='color:{colour}'>{word}</span>"
            if finding:
                line += f"<br>&nbsp;&nbsp;&nbsp;&nbsp;{finding}"
            lines.append(line)
        self.text.setText("<br>".join(lines))
        self.adjustSize()

    # ---- placement
    def place(self, x: int, y: int) -> None:
        """Put the tip beside the cursor (Qt coordinates of the parent), flipped to stay inside the parent."""
        parent = self.parentWidget()
        pw, ph = (parent.width(), parent.height()) if parent else (10_000, 10_000)
        w, h = self.width(), self.height()
        px = x + OFFSET[0]
        if px + w > pw - 4:
            px = max(4, x - OFFSET[0] - w)
        py = y + OFFSET[1]
        if py + h > ph - 4:
            py = max(4, y - OFFSET[1] - h)
        self.move(px, py)
        if not self.isVisible():
            self.show()
        self.raise_()
