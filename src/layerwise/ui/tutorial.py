"""The first-run tutorial: a welcome card, coach-mark overlays over the real window, and two tours.

Paul, 08/12/2026: "on first time opening the software... a welcome screen appears and prompts the user to click
Start tutorial... it highlights areas of the UI and explains what this part means... a part appears on the build
plate and shows the user about selecting and changing the orientation and how the keys work... prompts the user
through the fixing wizard... if you want to do the tutorial again it will be available in the options at the top".

Three pieces, none of which changes the window underneath:

  WelcomeDialog   frameless, centred over the window like the please-wait box. Its first page asks for the look
                  (Paul, 08/12/2026: "the first thing we should ask the user is if they want to use Dark or Light
                  mode... between 2 icons"): two painted tiles, a small picture of the window in each theme, applied
                  to the real window the moment one is clicked. Its second page is the welcome: the bracket turning
                  from red to green on the left, two lines and Start the tutorial / Not now on the right. Shown once
                  after the licence box on a first start (tutorial/offered in the settings); Help > Start the
                  tutorial goes straight to the tour.
  CoachOverlay    one translucent widget over the whole window with a rounded cut-out around the step's target
                  widget and a card beside it (step k of n, Back, Next, Skip the tour, and on a try-it step the
                  sentence saying what to do plus "Do it for me"). Mouse events outside the cut-out stop here; on
                  a try-it step the cut-out is left out of the widget's mask, so the real widget under it gets the
                  clicks. Enter is Next, Esc is Skip, Left is Back. The target is tracked on resize and on a timer,
                  so UI size, window size and the panel's scrolling do not matter.
  Tour            the step list and the current index. Targets are the window's own widgets, never pixel
                  positions. A try-it step listens for one of the window's own signals, or polls a condition, and
                  says Done when it happens; "Do it for me" calls the same method a click would. NOTHING is
                  mandatory (Paul, 09/12/2026: "remove the mandatory steps"; going Back to a step he had just
                  completed had left Next greyed until he pressed Do it for me): Next and Back work on every step,
                  and each step's `before` sets up what it needs (the sample part, the wizard open or closed), so
                  a step reads right whichever way it is reached and whatever was skipped.

The window tour (eleven steps) explains every area; the fix-a-part tour (thirteen) loads the tutorial bracket
(assets/tutorial/bracket.step, the part that fails every check) and walks orientation, Scan and fix, the G-code
preview and the report. Both are built by `window_tour()` and `fix_tour()` at the bottom.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, QSettings, Qt,
                            QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtGui import QLinearGradient, QPolygonF
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from layerwise import APP_NAME, brand

OFFERED_KEY = "tutorial/offered"
CARD_WIDTH = 320
HOLE_PAD = 6
HOLE_RADIUS = 8
RING_OUT, RING_IN = 5, 3        # the frame round a target that sits inside another cut-out: how far it reaches out and in


def settings() -> QSettings:
    return QSettings("CDG 3D TECH", APP_NAME)


# ---- the welcome card --------------------------------------------------------------------------------------
class BracketArt(QWidget):
    """The tutorial bracket's silhouette, red turning to green and back: the promise of the product in one picture,
    drawn here so it is crisp at every UI size and in both themes."""

    def __init__(self, parent: QWidget | None = None, size: int = 180) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._t = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(5200)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._tick)
        self._anim.start()

    def _tick(self, v) -> None:
        self._t = float(v)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.width() / 120.0
        k = 1.0 - abs(2.0 * self._t - 1.0)                      # 0 -> 1 -> 0 over one loop
        mix = min(1.0, max(0.0, (k - 0.3) / 0.4))               # hold red, blend, hold green
        a, b = QColor(brand.FAIL), QColor(brand.OK)
        col = QColor(int(a.red() + (b.red() - a.red()) * mix), int(a.green() + (b.green() - a.green()) * mix),
                     int(a.blue() + (b.blue() - a.blue()) * mix))
        path = QPainterPath()
        path.moveTo(18 * s, 22 * s)
        for x, y in ((48, 22), (48, 32), (28, 32), (28, 58), (84, 58)):
            path.lineTo(x * s, y * s)
        path.arcTo(QRectF(75 * s, 58 * s, 18 * s, 18 * s), 90.0, -180.0)
        for x, y in ((74, 76), (74, 98), (18, 98)):
            path.lineTo(x * s, y * s)
        path.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.fillPath(path, col)
        p.setBrush(QColor(brand.NAVY))
        p.drawEllipse(QPointF(74 * s, 67 * s), 4.5 * s, 4.5 * s)
        p.drawEllipse(QPointF(38 * s, 40 * s), 3.5 * s, 3.5 * s)
        p.setBrush(QColor(brand.SKY))
        p.drawRect(QRectF(30 * s, 98 * s, 24 * s, 6 * s))


class ThemeTile(QFrame):
    """A small painted picture of the window in one theme: the panel with its button and rows, the view with the
    plate and a part, a sun or a moon in the corner. Click to choose."""
    chosen = Signal(str)

    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.name = name
        self.selected = False
        self.setFixedSize(190, 150)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_selected(self, on: bool) -> None:
        self.selected = on
        self.update()

    def mousePressEvent(self, event) -> None:
        self.chosen.emit(self.name)

    def paintEvent(self, event) -> None:
        t = brand.THEMES[self.name]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        # the frame: sky when chosen
        p.setPen(QPen(QColor(brand.SKY if self.selected else brand.LIGHT_GREY), 3 if self.selected else 1))
        p.setBrush(QColor(t["PAPER"]))
        p.drawRoundedRect(QRectF(1.5, 1.5, w - 3, h - 28), 8, 8)
        # the panel strip
        px, py, pw, ph = 8, 8, 56, h - 42
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t["PANEL"]))
        p.drawRoundedRect(QRectF(px, py, pw, ph), 4, 4)
        p.setBrush(QColor(brand.NAVY if self.name == "light" else brand.BLUE))
        p.drawRoundedRect(QRectF(px + 6, py + 8, pw - 12, 9), 2, 2)
        for i, col in enumerate((brand.OK, brand.FAIL, brand.WARN, brand.OK)):
            y = py + 26 + i * 12
            p.setBrush(QColor(t["TRACK"]))
            p.drawRoundedRect(QRectF(px + 6, y, pw - 20, 5), 2, 2)
            p.setBrush(QColor(col))
            p.drawEllipse(QPointF(px + pw - 9, y + 2.5), 2.5, 2.5)
        # the view: gradient, plate, a part
        vx, vy, vw, vh = px + pw + 6, py, w - (px + pw + 6) - 8, ph
        grad = QLinearGradient(0, vy, 0, vy + vh)
        grad.setColorAt(0.0, QColor(t["VIEW_TOP"]))
        grad.setColorAt(1.0, QColor(t["VIEW_BOTTOM"]))
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(vx, vy, vw, vh), 4, 4)
        cx, cy = vx + vw / 2, vy + vh * 0.62
        p.setBrush(QColor(t["PLATE"]))
        p.drawPolygon(QPolygonF([QPointF(cx - 46, cy), QPointF(cx, cy - 20), QPointF(cx + 46, cy), QPointF(cx, cy + 20)]))
        p.setBrush(QColor(brand.OK))
        p.drawPolygon(QPolygonF([QPointF(cx - 18, cy - 2), QPointF(cx, cy - 11), QPointF(cx + 18, cy - 2), QPointF(cx, cy + 7)]))
        p.drawPolygon(QPolygonF([QPointF(cx - 18, cy - 2), QPointF(cx, cy + 7), QPointF(cx, cy + 21), QPointF(cx - 18, cy + 12)]))
        p.setBrush(QColor(brand.FAIL))
        p.drawPolygon(QPolygonF([QPointF(cx, cy + 7), QPointF(cx + 18, cy - 2), QPointF(cx + 18, cy + 12), QPointF(cx, cy + 21)]))
        # sun or moon
        gx, gy = vx + vw - 14, vy + 13
        if self.name == "light":
            p.setBrush(QColor(brand.WARN))
            p.drawEllipse(QPointF(gx, gy), 5, 5)
            p.setPen(QPen(QColor(brand.WARN), 1.5))
            for k in range(8):
                import math
                a = k * math.pi / 4
                p.drawLine(QPointF(gx + 7 * math.cos(a), gy + 7 * math.sin(a)), QPointF(gx + 9.5 * math.cos(a), gy + 9.5 * math.sin(a)))
            p.setPen(Qt.PenStyle.NoPen)
        else:
            p.setBrush(QColor(brand.SKY))
            p.drawEllipse(QPointF(gx, gy), 6, 6)
            p.setBrush(QColor(t["VIEW_TOP"]))
            p.drawEllipse(QPointF(gx + 3, gy - 2), 5.5, 5.5)
        # the label
        p.setPen(QColor(brand.GREY))
        f = p.font()
        f.setBold(self.selected)
        p.setFont(f)
        p.drawText(QRectF(0, h - 24, w, 22), Qt.AlignmentFlag.AlignCenter, "Light" if self.name == "light" else "Dark")


class WelcomeDialog(QDialog):
    """Returns Accepted for Start the tutorial, Rejected for Not now. With `ask_theme` the first page asks for
    Light or Dark and applies it to the window as it is clicked."""

    def __init__(self, parent, ask_theme: bool = True) -> None:
        super().__init__(parent)
        self.win = parent
        self.setWindowTitle(f"Welcome to {APP_NAME}")
        self.setModal(True)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("welcome")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        self.pages = QStackedWidget()
        outer.addWidget(self.pages)

        # ---- page one: the look
        look = QWidget()
        ll = QVBoxLayout(look)
        ll.setContentsMargins(24, 22, 24, 20)
        ll.setSpacing(12)
        t1 = QLabel("Choose your style")
        t1.setObjectName("Title")
        t1.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        ll.addWidget(t1)
        s1 = QLabel("Light or dark. You can change it any time with the button at the top of the panel.")
        s1.setWordWrap(True)
        s1.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        ll.addWidget(s1)
        tiles = QHBoxLayout()
        tiles.setSpacing(24)
        tiles.addStretch(1)
        self.tiles = {name: ThemeTile(name) for name in ("light", "dark")}
        for name, tile in self.tiles.items():
            tile.chosen.connect(self._choose_theme)
            tiles.addWidget(tile)
        tiles.addStretch(1)
        ll.addLayout(tiles)
        ll.addStretch(1)
        b1 = QHBoxLayout()
        b1.addStretch(1)
        self.btn_continue = QPushButton("Continue")
        self.btn_continue.clicked.connect(lambda: self.pages.setCurrentIndex(1))
        b1.addWidget(self.btn_continue)
        ll.addLayout(b1)
        self.pages.addWidget(look)

        # ---- page two: the welcome
        welcome = QWidget()
        row = QHBoxLayout(welcome)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        art = QWidget()
        art.setObjectName("welcomeArt")
        art.setFixedWidth(220)
        al = QVBoxLayout(art)
        al.setContentsMargins(20, 20, 20, 20)
        al.addStretch(1)
        al.addWidget(BracketArt(art), alignment=Qt.AlignmentFlag.AlignCenter)
        al.addStretch(1)
        row.addWidget(art)
        col = QVBoxLayout()
        col.setContentsMargins(24, 22, 24, 20)
        col.setSpacing(10)
        title = QLabel(f"Welcome to {APP_NAME}")
        title.setObjectName("Title")
        col.addWidget(title)
        text = QLabel("Open a part, use the 10 DfAM rules checker to see where it breaks them, and apply fixes (STEP "
                      "format only). The tutorial takes about 5 minutes and uses a sample part so you can see how "
                      f"{APP_NAME} works. You can run it again at any time from the Help menu above.")
        text.setWordWrap(True)
        text.setMinimumWidth(340)
        col.addWidget(text)
        col.addStretch(1)
        btns = QHBoxLayout()
        self.btn_start = QPushButton("Start the tutorial")
        self.btn_start.setDefault(True)
        self.btn_start.clicked.connect(self.accept)
        btns.addWidget(self.btn_start)
        self.btn_later = QPushButton("Not now")
        self.btn_later.setObjectName("Secondary")
        self.btn_later.clicked.connect(self.reject)
        btns.addWidget(self.btn_later)
        btns.addStretch(1)
        col.addLayout(btns)
        row.addLayout(col, 1)
        self.pages.addWidget(welcome)
        self._restyle()
        self._mark_theme(brand.CURRENT)
        self.pages.setCurrentIndex(0 if ask_theme else 1)

    def _restyle(self) -> None:
        self.setStyleSheet(f"QDialog#welcome {{ background: {brand.PANEL}; border: 1px solid {brand.LIGHT_GREY}; border-radius: 8px; }}"
                           f"QWidget#welcomeArt {{ background: {brand.NAVY}; border-top-left-radius: 8px; border-bottom-left-radius: 8px; }}"
                           f"QDialog#welcome QLabel {{ background: transparent; }}")

    def _mark_theme(self, name: str) -> None:
        for n, tile in self.tiles.items():
            tile.set_selected(n == name)

    def _choose_theme(self, name: str) -> None:
        if hasattr(self.win, "set_theme"):
            self.win.set_theme(name)
        else:
            brand.set_theme(name)
        self._mark_theme(name)
        self._restyle()
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.adjustSize()
        self.setFixedSize(self.size())
        parent = self.parentWidget()
        if parent is not None:
            g = parent.geometry()
            centre = parent.mapToGlobal(g.center() - g.topLeft())
            self.move(centre.x() - self.width() // 2, centre.y() - self.height() // 2)


# ---- the steps ---------------------------------------------------------------------------------------------
@dataclass
class Step:
    title: str
    text: str
    target: Callable[[], object] | None = None    # () -> QWidget, QRect (window coords) or None for the whole window
    side: str = "auto"                             # "right", "left", "below", "above", "centre" or "auto"
    also: Callable[[], object] | None = None      # a second cut-out (the view, so the model shows and takes the mouse)
    before: Callable[[], None] | None = None       # runs when the step appears (load the part, open the wizard)
    after: Callable[[], None] | None = None        # runs when the step is left (stop a demo, fade the example out)
    try_text: str = ""                             # the "try it" sentence; makes this a try-it step (never mandatory)
    signal: object | None = None                   # a Qt signal that marks the try-it done ("Done." on the card)
    poll: Callable[[], bool] | None = None         # or a condition polled every 300 ms
    do_it: Callable[[], None] | None = None        # "Do it for me"
    pass_through: bool = False                     # let the mouse reach the target through the cut-out
    attention: Callable[[], bool] | None = None    # True: frame the target in amber, thicker (press THIS: the Skip button)
    next_label: str = ""                           # the primary button's text on this step (default Next / Finish)
    skip_label: str = ""                           # the skip link's text on this step (default Skip the tour)

    @property
    def try_it(self) -> bool:
        return bool(self.try_text)


# ---- the overlay -------------------------------------------------------------------------------------------
class CoachOverlay(QWidget):
    nextRequested = Signal()
    backRequested = Signal()
    skipRequested = Signal()
    doItRequested = Signal()

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.win = window
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._hole: QRect | None = None            # the target's cut-out: the card sits beside this one
        self._holes: list[QRect] = []              # every cut-out drawn and, on a pass-through step, unmasked
        # A target INSIDE the second cut-out (the wizard's card or its Skip button, inside the view): the view is
        # left out of this widget's mask so the mouse reaches it, which also means nothing painted there shows.
        # The box round Skip had never been drawn at all (Paul, 10/12/2026: "we should highlight a box over the
        # skip button"). Its frame is put back into the mask as a thin band and painted there.
        self._ring: QRect | None = None
        self._attention = False
        self._step: Step | None = None
        self._done = False
        dark = QColor(brand.PAPER).lightness() < 128
        self._dim = QColor(0, 0, 0, 170) if dark else QColor(20, 42, 121, 150)
        self._edge = QColor(brand.SKY)
        self.card = QFrame(self)
        self.card.setObjectName("coachCard")
        self.card.setStyleSheet(
            f"QFrame#coachCard {{ background: {brand.PANEL}; border: 1px solid {brand.LIGHT_GREY}; border-radius: 8px; }}"
            f"QFrame#coachCard QLabel {{ background: transparent; color: {brand.GREY}; }}"
            f"QLabel#coachKicker {{ color: {brand.BLUE}; font-weight: 600; font-size: 11px; letter-spacing: 1px; }}"
            f"QLabel#coachTitle {{ color: {brand.NAVY}; font-weight: 700; font-size: 15px; }}"
            f"QLabel#coachTry {{ color: {brand.GREY}; font-style: italic; }}"
            f"QPushButton#coachLink {{ border: none; background: none; color: {brand.BLUE}; text-decoration: underline; padding: 0; }}")
        self.card.setFixedWidth(CARD_WIDTH)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(6)
        self.lbl_kicker = QLabel("")
        self.lbl_kicker.setObjectName("coachKicker")
        self.lbl_title = QLabel("")
        self.lbl_title.setObjectName("coachTitle")
        self.lbl_title.setWordWrap(True)
        self.lbl_text = QLabel("")
        self.lbl_text.setWordWrap(True)
        self.lbl_try = QLabel("")
        self.lbl_try.setObjectName("coachTry")
        self.lbl_try.setWordWrap(True)
        for w in (self.lbl_kicker, self.lbl_title, self.lbl_text, self.lbl_try):
            lay.addWidget(w)
        self.btn_do = QPushButton("Do it for me")
        self.btn_do.setObjectName("coachLink")
        self.btn_do.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_do.clicked.connect(self.doItRequested.emit)
        lay.addWidget(self.btn_do, alignment=Qt.AlignmentFlag.AlignLeft)
        row = QHBoxLayout()
        self.btn_skip = QPushButton("Skip the tour")
        self.btn_skip.setObjectName("coachLink")
        self.btn_skip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_skip.clicked.connect(self.skipRequested.emit)
        row.addWidget(self.btn_skip)
        row.addStretch(1)
        self.btn_back = QPushButton("Back")
        self.btn_back.setObjectName("Secondary")
        self.btn_back.clicked.connect(self.backRequested.emit)
        row.addWidget(self.btn_back)
        self.btn_next = QPushButton("Next")
        self.btn_next.setDefault(True)
        self.btn_next.clicked.connect(self.nextRequested.emit)
        row.addWidget(self.btn_next)
        lay.addLayout(row)
        self._track = QTimer(self)
        self._track.setInterval(100)                 # the target is followed closely while the window is dragged
        self._track.timeout.connect(self._relayout)
        window.installEventFilter(self)
        self.setGeometry(window.rect())

    # ---- showing a step ----------------------------------------------------------------------------------
    @staticmethod
    def _scroll_into_view(step: Step) -> None:
        """A target inside the panel's scroll area may be below the fold (Paul, 08/12/2026: steps 8 and 9 showed a
        card in the corner and no spotlight): scroll so it is on screen before the cut-out is measured."""
        if step.target is None:
            return
        t = step.target()
        if not isinstance(t, QWidget):
            return
        parent = t.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(t, 0, 24)
                return
            parent = parent.parentWidget()

    def show_step(self, step: Step, index: int, total: int) -> None:
        self._step = step
        self._done = False
        self._scroll_into_view(step)
        self.lbl_kicker.setText(f"STEP {index + 1} OF {total}")
        self.lbl_title.setText(step.title)
        self.lbl_text.setText(step.text)
        self.lbl_try.setText(step.try_text)
        self.lbl_try.setVisible(step.try_it)
        self.btn_do.setVisible(step.try_it and step.do_it is not None)
        self.btn_back.setEnabled(index > 0)
        self.btn_next.setText(step.next_label or ("Finish" if index == total - 1 else "Next"))
        self.btn_skip.setText(step.skip_label or "Skip the tour")
        self.btn_next.setEnabled(True)               # a try-it is an invitation, never a gate
        self.card.adjustSize()
        self._relayout()
        self.show()
        self.raise_()
        self.setFocus()
        self._track.start()

    def mark_done(self) -> None:
        """The try-it step's thing was done: the card says so (Next was never waiting for it)."""
        if self._step is None or self._done or not self._step.try_it:
            return
        self._done = True
        self.lbl_try.setText(self.lbl_try.text() + "   Done.")
        self.card.adjustSize()
        self.btn_next.setFocus()

    def hide_step(self) -> None:
        self._track.stop()
        self._step = None                            # a relayout still queued for this card does nothing
        self.hide()

    # ---- geometry ----------------------------------------------------------------------------------------
    def _rect_of(self, f: Callable[[], object] | None) -> QRect | None:
        """A target or `also` callable's rect in window coordinates, padded; None when there is nothing to show."""
        if f is None:
            return None
        t = f()
        if t is None:
            return None
        if isinstance(t, QRect):
            r = t
        else:
            w: QWidget = t
            if not w.isVisible():
                return None
            r = QRect(w.mapTo(self.win, QPoint(0, 0)), w.size())
        r = r.adjusted(-HOLE_PAD, -HOLE_PAD, HOLE_PAD, HOLE_PAD)
        return r.intersected(self.rect())

    def _target_rect(self) -> QRect | None:
        step = self._step
        return None if step is None else self._rect_of(step.target)

    def _relayout(self) -> None:
        if self._step is None:
            return
        self.setGeometry(self.win.rect())
        hole = self._target_rect()
        also = self._rect_of(self._step.also)
        holes = [h for h in (hole, also) if h is not None]
        ring = hole if (hole is not None and also is not None and hole != also and also.contains(hole)) else None
        attention = False
        if ring is not None and self._step.attention is not None:
            try:
                attention = bool(self._step.attention())
            except Exception:
                attention = False
        if holes != self._holes or ring != self._ring or attention != self._attention:
            self._hole, self._holes, self._ring, self._attention = hole, holes, ring, attention
            self.update()
        if self._step.pass_through and holes:
            region = QRegion(self.rect())
            for h in holes:
                region = region.subtracted(QRegion(h, QRegion.RegionType.Rectangle))
            if ring is not None:                             # the frame's band, back in: it paints, the middle stays live
                band = QRegion(ring.adjusted(-RING_OUT, -RING_OUT, RING_OUT, RING_OUT)).subtracted(
                    QRegion(ring.adjusted(RING_IN, RING_IN, -RING_IN, -RING_IN)))
                region = region.united(band)
            self._place_card(hole, also)
            self.setMask(region.united(QRegion(self.card.geometry())))   # the card stays whole over a cut-out
        else:
            self.clearMask()
            self._place_card(hole, also)

    def _place_card(self, hole: QRect | None, avoid: QRect | None = None) -> None:
        """Beside the target; off the second cut-out (`avoid`) when there is one, so the view stays clear."""
        self.card.adjustSize()
        cw, ch = self.card.width(), self.card.height()
        W, H = self.width(), self.height()
        gap = 14
        if hole is None:
            x, y = (W - cw) // 2, (H - ch) // 2
        elif avoid is not None and self._step is not None and self._step.side == "auto":
            x, y = hole.left(), hole.bottom() + gap           # below the target, pulled clear of the view
            if y + ch > H - 10:
                y = hole.top() - gap - ch
            if QRect(x, y, cw, ch).intersects(avoid):
                x = avoid.left() - gap - cw if avoid.left() > W // 2 or avoid.left() - gap - cw >= 10 else avoid.right() + gap
        else:
            side = self._step.side if self._step else "auto"
            if side == "auto":
                if hole.right() + gap + cw <= W:
                    side = "right"
                elif hole.left() - gap - cw >= 0:
                    side = "left"
                elif hole.bottom() + gap + ch <= H:
                    side = "below"
                else:
                    side = "above"
            if side == "right":
                x, y = hole.right() + gap, hole.top()
            elif side == "left":
                x, y = hole.left() - gap - cw, hole.top()
            elif side == "below":
                x, y = hole.left(), hole.bottom() + gap
            elif side == "above":
                x, y = hole.left(), hole.top() - gap - ch
            else:
                x, y = (W - cw) // 2, (H - ch) // 2
        x = max(10, min(x, W - cw - 10))
        y = max(10, min(y, H - ch - 10))
        self.card.move(x, y)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.OddEvenFill)
        path.addRect(QRectF(self.rect()))
        for h in self._holes:
            if h is not self._ring:                          # a target inside another cut-out is not a second hole
                path.addRoundedRect(QRectF(h), HOLE_RADIUS, HOLE_RADIUS)
        p.fillPath(path, self._dim)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for h in self._holes:
            if h is self._ring:
                continue
            p.setPen(QPen(self._edge, 2))
            p.drawRoundedRect(QRectF(h), HOLE_RADIUS, HOLE_RADIUS)
        if self._ring is not None:
            r = QRectF(self._ring)
            if self._attention:                              # press THIS: amber, thick, with a soft halo outside it
                amber = QColor(brand.WARN)
                halo = QColor(amber)
                halo.setAlpha(90)
                p.setPen(QPen(halo, 3))
                p.drawRoundedRect(r.adjusted(-2.5, -2.5, 2.5, 2.5), HOLE_RADIUS, HOLE_RADIUS)
                p.setPen(QPen(amber, 3))
            else:
                p.setPen(QPen(self._edge, 2))
            p.drawRoundedRect(r, HOLE_RADIUS - 2, HOLE_RADIUS - 2)

    # ---- events ------------------------------------------------------------------------------------------
    def eventFilter(self, obj, event) -> bool:
        if obj is self.win and event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            self._relayout()
            QTimer.singleShot(0, self._relayout)     # again once the window's own layouts have settled at the new size
        return False

    def mousePressEvent(self, event) -> None:
        event.accept()                                   # outside the cut-out: nothing underneath gets it

    def mouseReleaseEvent(self, event) -> None:
        event.accept()

    def keyPressEvent(self, event) -> None:
        k = event.key()
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.btn_next.isEnabled():
            self.nextRequested.emit()
        elif k == Qt.Key.Key_Escape:
            self.skipRequested.emit()
        elif k == Qt.Key.Key_Left and self.btn_back.isEnabled():
            self.backRequested.emit()
        else:
            super().keyPressEvent(event)


# ---- the tour ----------------------------------------------------------------------------------------------
class Tour(QObject):
    finished = Signal(bool)         # True when the last step was reached, False when skipped

    def __init__(self, window, steps: list[Step]) -> None:
        super().__init__(window)
        self.win = window
        self.steps = steps
        self.index = 0
        self.overlay: CoachOverlay | None = None
        self._shown: Step | None = None
        self._connected: tuple | None = None
        self._poll = QTimer(self)
        self._poll.setInterval(300)
        self._poll.timeout.connect(self._check_poll)
        self.active = False
        self._busy = False                           # a step is being set up (its `before` may show a please-wait box)

    def start(self) -> None:
        self.overlay = CoachOverlay(self.win)
        self.overlay.nextRequested.connect(self.next)
        self.overlay.backRequested.connect(self.back)
        self.overlay.skipRequested.connect(self.skip)
        self.overlay.doItRequested.connect(self.do_it)
        self.active = True
        self.index = 0
        self._show()

    def _show(self) -> None:
        self._busy = True
        try:
            self._unhook()
            self._leave_shown()
            step = self.steps[self.index]
            self._shown = step
            if step.before is not None:
                try:
                    step.before()
                except Exception as exc:
                    self.win.statusBar().showMessage(f"The tutorial could not set this step up ({exc}).")
        finally:
            self._busy = False
        if not self.active or self.overlay is None:      # the tour was closed while the step was being set up
            return
        self.overlay.show_step(step, self.index, len(self.steps))
        self.overlay.raise_()
        if step.try_it:
            if step.signal is not None:
                step.signal.connect(self._tried)
                self._connected = (step.signal, self._tried)
            if step.poll is not None:
                self._poll.start()

    def _leave_shown(self) -> None:
        step, self._shown = self._shown, None
        if step is not None and step.after is not None:
            try:
                step.after()
            except Exception:
                pass

    def _unhook(self) -> None:
        if self._connected is not None:
            sig, slot = self._connected
            try:
                sig.disconnect(slot)
            except Exception:
                pass
            self._connected = None
        self._poll.stop()

    def _tried(self, *args) -> None:
        if self.overlay is not None:
            self.overlay.mark_done()
        self._unhook()

    def _check_poll(self) -> None:
        step = self.steps[self.index]
        try:
            ok = bool(step.poll()) if step.poll else False
        except Exception:
            ok = False
        if ok:
            self._tried()

    def do_it(self) -> None:
        step = self.steps[self.index]
        if step.do_it is None or self._busy:
            return
        self._busy = True
        try:
            step.do_it()
        except Exception as exc:
            self.win.statusBar().showMessage(f"The tutorial could not do that ({exc}).")
        finally:
            self._busy = False
        if self.overlay is not None:
            self.overlay.raise_()
            self.overlay.mark_done()
        self._unhook()

    def next(self) -> None:
        if self._busy or not self.active:
            return
        if self.index >= len(self.steps) - 1:
            self.finish(True)
            return
        self.index += 1
        self._show()

    def back(self) -> None:
        if self._busy or not self.active or self.index == 0:
            return
        self.index -= 1
        self._show()

    def skip(self) -> None:
        self.finish(False)

    def finish(self, completed: bool) -> None:
        if not self.active:
            return
        self.active = False
        self._unhook()
        self._leave_shown()
        if self.overlay is not None:
            self.overlay.hide_step()
            self.overlay.deleteLater()
            self.overlay = None
        self.finished.emit(completed)


# ---- the two tours -------------------------------------------------------------------------------------------
def bracket_path():
    return brand.ASSETS / "tutorial" / "bracket.step"


def fade(widget: QWidget, start: float, end: float, ms: int, then: Callable[[], None] | None = None) -> None:
    """Fade a widget's opacity; the effect is removed again at full opacity so the widget renders normally."""
    old = getattr(widget, "_tutorial_fade", None)
    if old is not None:                              # Back then Next in quick succession: one animation at a time
        try:
            old.finished.disconnect()
            old.stop()
        except Exception:
            pass
    eff = widget.graphicsEffect()
    if not isinstance(eff, QGraphicsOpacityEffect):
        eff = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(eff)
    eff.setOpacity(start)
    anim = QPropertyAnimation(eff, b"opacity", widget)
    anim.setStartValue(start)
    anim.setEndValue(end)
    anim.setDuration(ms)
    anim.setEasingCurve(QEasingCurve.Type.InOutSine)

    def done():
        if end >= 0.999:
            widget.setGraphicsEffect(None)
        if then is not None:
            then()
    anim.finished.connect(done)
    widget._tutorial_fade = anim                     # keep it alive for its own duration
    anim.start()


def fade_in(widget: QWidget) -> None:
    fade(widget, 0.0, 1.0, 700)


def fade_stop(widget: QWidget) -> None:
    """Leave a faded widget at full strength at once (the step was left mid-fade)."""
    old = getattr(widget, "_tutorial_fade", None)
    if old is not None:
        try:
            old.finished.disconnect()
            old.stop()
        except Exception:
            pass
        widget._tutorial_fade = None
    if isinstance(widget.graphicsEffect(), QGraphicsOpacityEffect):
        widget.setGraphicsEffect(None)


class ColourDemo(QObject):
    """Step 8: cycle the Colour the model by box through a few checks so the model and the dots change as the card
    talks about them (Paul, 08/12/2026: the card "talks about colour but not showing anything")."""

    def __init__(self, panel) -> None:
        super().__init__(panel)
        self.panel = panel
        self.timer = QTimer(self)
        self.timer.setInterval(1400)
        self.timer.timeout.connect(self._step)
        self._order = ["01", "02", "06", "07", "all"]
        self._i = 0

    def start(self) -> None:
        self._i = 0
        self._step()
        self.timer.start()

    def _step(self) -> None:
        rid = self._order[self._i % len(self._order)]
        self._i += 1
        idx = self.panel.cmb_active.findData(rid)
        if idx >= 0:
            self.panel.cmb_active.setCurrentIndex(idx)

    def stop(self) -> None:
        self.timer.stop()
        idx = self.panel.cmb_active.findData("all")
        if idx >= 0:
            self.panel.cmb_active.setCurrentIndex(idx)


def _viewcube_rect(vp):
    """The view cube is drawn by VTK in the viewport's top-right corner, not a widget: its rect from the cube's own
    size and margin (ui/viewcube.py)."""
    from layerwise.ui.viewcube import MARGIN_PX, SIZE_PX

    def f():
        win = vp.window()
        g = QRect(vp.mapTo(win, QPoint(0, 0)), vp.size())
        return QRect(g.right() - MARGIN_PX - SIZE_PX, g.top() + MARGIN_PX, SIZE_PX, SIZE_PX)
    return f


def _union(*widgets: QWidget):
    """A rect in window coordinates round several widgets (the button row, Auto-orient + Reset)."""
    def f():
        win = widgets[0].window()
        r = None
        for w in widgets:
            if not w.isVisible():
                continue
            g = QRect(w.mapTo(win, QPoint(0, 0)), w.size())
            r = g if r is None else r.united(g)
        return r
    return f


def window_tour(win) -> Tour:
    p, vp = win.panel, win.viewport
    cam0 = {"pos": None}
    demo = ColourDemo(p)

    def remember_camera():
        cam0["pos"] = np.asarray(vp.plotter.camera.position, dtype=float)

    def camera_moved() -> bool:
        if cam0["pos"] is None:
            return False
        return float(np.linalg.norm(np.asarray(vp.plotter.camera.position, dtype=float) - cam0["pos"])) > 1.0

    def load_sample():
        """The sample bracket is in the view from step 1 (Paul, 08/12/2026: "the model can load right away"); it stays
        for the rest of the tour and the fix tour uses it too. start_tutorial has asked already if a model was up."""
        if win.model is None or win.model.path != bracket_path():
            win.open_path(bracket_path(), checks="now")
            vp.reset_camera()

    def example_findings():
        """Step 5: the sample's findings fade in (Paul, 08/12/2026: "shows no findings")."""
        load_sample()
        fade_in(p.lst)

    def example_done():
        fade_stop(p.lst)

    steps = [
        Step("What LayerWise does",
             "Open a part, see where it breaks the 10 rules of printing, fix it, and print it. This tour shows you round "
             "the window with a sample part loaded; the next one fixes it.", None, "centre", before=load_sample),
        Step("Open model",
             "STEP, STL, OBJ or 3MF, or drop a file anywhere on the window. STEP is the only format supported for "
             "fixing.", lambda: p.btn_open),
        Step("Printer profile",
             "Layer height and nozzle size are set here. It is worth getting these right, so if you are printing with "
             "a 0.4 mm nozzle, set that here.", lambda: p.grp_profile),
        Step("The ten DfAM checks",
             "One row per rule, each with a traffic-light dot. The colours are as follows: green is clean, amber "
             "struggles, red fails (these are the sample part's). Untick a check to leave it out while you work; Run "
             "DfAM Simulation Check switches them all back on.", lambda: p.grp_checks,
             before=load_sample),
        Step("Findings",
             "Information about each failed point, as text.",
             lambda: p.lst, before=example_findings, after=example_done),
        Step("The view",
             "Left-drag orbits, right-drag pans, the wheel zooms. Home resets the camera and W is wireframe.",
             lambda: vp, "left", before=remember_camera, try_text="Try it: drag in the view to orbit.",
             poll=camera_moved, pass_through=True),
        Step("The view cube",
             "Click a face to look from there, use the arrows to move round, and use the house icon to reset the view.",
             _viewcube_rect(vp), "left",
             before=remember_camera, try_text="Try it: click a face on the cube.", poll=camera_moved,
             pass_through=True),
        Step("Colour the model by",
             "One check at a time, or all of them. Green is clean, amber is rough, red fails. Watch the model and the "
             "dots follow as the box cycles through a few checks. Orbit the view meanwhile if you like, to see how the "
             "operations are performed.",
             lambda: p.grp_colour, also=lambda: vp, before=demo.start, after=demo.stop, pass_through=True),
        Step("Orientation",
             "\"R\" turns the part with the orbit rings, \"F\" lays a face on the plate, Auto-orient finds the least "
             "support, Reset goes back to as loaded. Every rotation re-seats the part and re-runs the checks.",
             lambda: p.grp_orient),
        Step("Run, preview, export",
             "\"Run DfAM Simulation Check\" paints every check, and runs them when you opened a part with \"Position "
             "the part first\". \"Scan and Fix\" appears under it for STEP files. \"G Code Viewer\" slices with the "
             "bundled engine and pages through the layers. \"Export As\" gives the DfAM overview document, a "
             "schematics PDF or the model as STEP, STL, OBJ or 3MF.",
             _union(p.btn_run, p.btn_preview, p.btn_export)),
        Step("Menus and Help",
             "Software features can be found up here.", lambda: win.menuBar(), "below"),
    ]
    return Tour(win, steps)


def fix_tour(win) -> Tour:
    p, vp = win.panel, win.viewport
    # Every step sets up what it needs in `before`, so it reads right reached by Next, by Back, or with the steps
    # before it skipped (Paul, 09/12/2026). `pristine` is the sample exactly as loaded (a fix swaps the model object,
    # a rotation does not); `log` carries the fixes applied so far across the wizard being closed and reopened by
    # the tour, so Finish still has them to write.
    # `user_closed`: the user closed the wizard themself (Finish, or its X), as opposed to the tour closing it to
    # set a step up. Then the Finish step shows as done over the fixed part and does not open the wizard again.
    state = {"pristine": None, "log": [], "closing": False, "user_closed": False}

    def rotated() -> bool:
        return not np.allclose(win.cum_rotation, np.eye(3))

    def close_wizard():
        if vp.previewing:
            win.exit_preview()
        if win.wizard is not None and win.wizard.active:
            state["closing"] = True
            try:
                win.wizard.stop()
            finally:
                state["closing"] = False

    def whole_part():
        """After the wizard: closed, and the camera off its last finding so the fixed part is seen whole."""
        close_wizard()
        vp.reset_camera()

    def have_sample() -> bool:
        return win.model is not None and win.model.path == bracket_path()

    def fresh_part():
        """The sample exactly as it loads: unfixed and unrotated (steps 1 and 2)."""
        close_wizard()
        if not have_sample() or win.model is not state["pristine"] or rotated():
            win.open_path(bracket_path(), checks="now")
            state["pristine"] = win.model
            state["log"] = []
        if win.checks_held or not win.results:
            win.run_simulation()
        vp.reset_camera()

    def part_ready():
        """The sample in the view with the wizard and the G-code view closed; fixes and rotations stay."""
        close_wizard()
        if not have_sample():
            fresh_part()

    def under_start():
        part_ready()
        if float(vp.plotter.camera.position[2]) < 0.0:      # already underneath (Back): start from above again
            vp.reset_camera()

    def before_scan():
        """Scan and Fix starts from the pose the file loaded in, so the findings are the ones the next steps talk
        about (the lip refused for the holes behind it) however the part was turned in the steps before."""
        part_ready()
        if rotated():
            win._rotate_to_loaded()
        p.set_mode("")

    def wizard_open():
        """The wizard up, started here if the Scan and Fix step was skipped or it was closed since."""
        if vp.previewing:
            win.exit_preview()
        if not have_sample():
            fresh_part()
        if win.wizard is None or not win.wizard.active:
            win.scan_and_fix()

    def finish_ready():
        """The Finish step: the wizard up to press Finish on, unless the user has finished it already."""
        if state["user_closed"] and (win.wizard is None or not win.wizard.active):
            if vp.previewing:
                win.exit_preview()
            return
        wizard_open()

    def on_wizard_closed(w):
        state["log"] = list(w.log)
        if state["closing"]:
            return
        state["user_closed"] = True
        # Closed by hand on the Fix every finding step (Paul, 10/12/2026: "i clicked finish early.. and now the fix
        # every finding step appears, however i closed the fix wizard"): that step is over, so the tour moves on to
        # Finish, which shows as done over the fixed part.
        t = win.tour
        if t is not None and t.active and t.steps[t.index].title == "Fix every finding":
            QTimer.singleShot(0, lambda: t.next() if (t.active and t.steps[t.index].title == "Fix every finding") else None)

    def on_wizard_started():
        w = win.wizard
        if w is None:
            return
        state["user_closed"] = False
        if state["log"] and not w.log:                       # fixes from before it was closed: Finish writes them too
            w.log.extend(state["log"])
            if not w.queue:
                w.card.show_done(len(w.log), bool(w.undo))
        w.closed.connect(lambda w=w: on_wizard_closed(w))

    def looked_under() -> bool:
        return float(vp.plotter.camera.position[2]) < 0.0

    def wizard_card():
        w = win.wizard
        return w.card if (w is not None and w.active) else None

    def wizard_target():
        """The card, or its Skip button while the current fix is refused (the lip's chamfer would cover the holes
        behind it; Paul, 08/12/2026: "highlight the skip button"). The overlay re-reads this every 300 ms."""
        w = win.wizard
        if w is None or not w.active:
            return None
        c = w.card
        if not c.btn_apply.isEnabled() and "Left as it is" in c.lbl_verdict.text():
            return c.btn_skip
        return c

    def wizard_done() -> bool:
        w = win.wizard
        return w is not None and w.active and not w.queue

    def apply_all_remaining():
        w = win.wizard
        for _ in range(40):
            if w is None or not w.active or not w.queue:
                break
            w.apply_all()
            QApplication.processEvents()

    def wizard_closed() -> bool:
        return win.wizard is None or not win.wizard.active

    steps = [
        Step("Fix a part",
             "Let's attempt to fix a part now. The sample bracket fails nearly every check on purpose, and the repair "
             "wizard puts each one right. Would you like to try?", None, "centre", next_label="Yes", skip_label="No"),
        Step("The sample part",
             "A part as it would be injection moulded. The checks have run: nearly everything is red on purpose. Read "
             "the dots in the checks list and the findings under them.", lambda: vp, "left", before=fresh_part),
        Step("Look underneath",
             "Orbit under the part so that you can see the counterbore hole under the plate. We will fix this later.",
             lambda: vp, "left", before=under_start, try_text="Try it: orbit until you see the underside of the part.",
             poll=looked_under, pass_through=True),
        Step("Rotate with the rings",
             "Press Rotate (\"R\"), then click and drag a ring to turn the part. It re-seats on the plate and every "
             "check re-runs; watch the colours change.", lambda: p.btn_rotate, also=lambda: vp, before=part_ready,
             try_text="Try it: turn the part around any axis.", signal=win.modelTransformed,
             do_it=lambda: win._rotate_step("x", 90.0), pass_through=True, after=lambda: p.set_mode("")),
        Step("Lay on face",
             "Press Lay on face (\"F\") and click one of the highlighted faces to put it on the plate, so that face "
             "touches the build plate.",
             lambda: p.btn_lay, also=lambda: vp, before=part_ready, try_text="Try it: lay the part on another face.",
             signal=win.modelTransformed, do_it=lambda: win._rotate_step("x", -90.0), pass_through=True,
             after=lambda: p.set_mode("")),
        Step("Auto-orient and Reset",
             "Auto-orient finds the pose that needs the least support and re-seats the part on it. Reset goes back to "
             "the pose the file was loaded in. The wizard fixes the design, not the print pose, so either is fine "
             "before Scan and Fix.", _union(p.btn_auto, p.btn_reset), before=part_ready),
        Step("Scan and Fix",
             "Scan and Fix starts the repair wizard. It builds a fix list of every finding it can repair, then takes "
             "you through them one feature at a time so you can choose how each one is changed. The tour has put the "
             "part back in the pose it loaded in, so the list matches the next steps.", lambda: p.btn_fix,
             before=before_scan, try_text="Try it: click \"Scan and Fix\".", signal=win.wizardStarted,
             do_it=win.scan_and_fix, pass_through=True),
        Step("The fix card",
             "The options are tabs, the star marks the recommended one, the blue solid is the fix drawn over the faint "
             "original, and the green line says whether the check clears. The numbers under the tabs are yours to "
             "change.", wizard_card, "left", before=wizard_open),
        Step("Fix every finding",
             "Apply each fix, or Apply to all similar for a whole kind at once. The lip's chamfer is refused because "
             "it would cover the holes behind it: press \"Skip\" and it is left for support in your slicer of choice.",
             wizard_target, "left", also=lambda: vp, before=wizard_open,
             try_text="Try it: Apply each one, or Apply to all similar.", poll=wizard_done, do_it=apply_all_remaining,
             pass_through=True, attention=lambda: wizard_target() is not None and wizard_target() is not wizard_card()),
        Step("Finish",
             "Finish writes the fixed STEP beside the original and gives you the change summary to mirror in your CAD.",
             lambda: wizard_card() or vp, "left", before=finish_ready,     # the fixed part once the wizard has closed
             try_text="Try it: press \"Finish\" and choose what to export.",
             poll=wizard_closed, do_it=lambda: win.wizard.stop() if win.wizard else None, pass_through=True),
        Step("G Code Viewer",
             "Slices the fixed part with the bundled engine when you want it: the slider pages through the layers and "
             "the toggles show walls, top and bottom, and infill.", lambda: p.btn_preview, before=whole_part),
        Step("Export As",
             "The DfAM overview document (HTML or PDF, every check's picture and advice), a schematics PDF drawing "
             "sheet, or the fixed model as STEP, STL, OBJ or 3MF.",
             lambda: p.btn_export, before=close_wizard),
        Step("That is the tour",
             "The tour can be accessed at any time in the \"Help\" menu, and the sample part is under File > Open the "
             "sample part if you wish to try it yourself without the tour overlay.",
             lambda: win.menuBar(), "below", before=close_wizard),
    ]
    tour = Tour(win, steps)
    win.wizardStarted.connect(on_wizard_started)

    def unhook(_completed: bool) -> None:
        try:
            win.wizardStarted.disconnect(on_wizard_started)
        except Exception:
            pass
    tour.finished.connect(unhook)
    return tour
