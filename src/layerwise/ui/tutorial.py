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
                  positions. A try-it step waits on one of the window's own signals, or polls a condition, and
                  "Do it for me" calls the same method a click would.

The window tour (ten steps) explains every area; the fix-a-part tour (twelve) loads the tutorial bracket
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
        t1 = QLabel("Choose your look")
        t1.setObjectName("Title")
        t1.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        ll.addWidget(t1)
        s1 = QLabel("Light or dark, applied as you click. You can change it any time with the button at the top of the panel.")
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
        text = QLabel("Open a part, see where it breaks the ten rules of printing, fix it, and print it. The tutorial "
                      "takes about five minutes and uses a sample part. You can run it again any time from Help.")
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
    try_text: str = ""                             # the "try it" sentence; makes this a try-it step
    signal: object | None = None                   # a Qt signal that marks the try-it done
    poll: Callable[[], bool] | None = None         # or a condition polled every 300 ms
    do_it: Callable[[], None] | None = None        # "Do it for me"
    pass_through: bool = False                     # let the mouse reach the target through the cut-out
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
        self._track.setInterval(300)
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
        self.btn_next.setEnabled(not step.try_it)
        self.card.adjustSize()
        self._relayout()
        self.show()
        self.raise_()
        self.setFocus()
        self._track.start()

    def mark_done(self) -> None:
        """The try-it step's thing was done: the card says so and Next lights up."""
        if self._step is None or self._done:
            return
        self._done = True
        self.lbl_try.setText(self.lbl_try.text() + "   Done.")
        self.btn_next.setEnabled(True)
        self.btn_next.setFocus()

    def hide_step(self) -> None:
        self._track.stop()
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
        if holes != self._holes:
            self._hole, self._holes = hole, holes
            self.update()
        if self._step.pass_through and holes:
            region = QRegion(self.rect())
            for h in holes:
                region = region.subtracted(QRegion(h, QRegion.RegionType.Rectangle))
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
            path.addRoundedRect(QRectF(h), HOLE_RADIUS, HOLE_RADIUS)
        p.fillPath(path, self._dim)
        p.setPen(QPen(self._edge, 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for h in self._holes:
            p.drawRoundedRect(QRectF(h), HOLE_RADIUS, HOLE_RADIUS)

    # ---- events ------------------------------------------------------------------------------------------
    def eventFilter(self, obj, event) -> bool:
        if obj is self.win and event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            self._relayout()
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
        self._unhook()
        self._leave_shown()
        step = self.steps[self.index]
        self._shown = step
        if step.before is not None:
            try:
                step.before()
            except Exception as exc:
                self.win.statusBar().showMessage(f"The tutorial could not set this step up ({exc}).")
        self.overlay.show_step(step, self.index, len(self.steps))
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
        if step.do_it is None:
            return
        try:
            step.do_it()
        except Exception as exc:
            self.win.statusBar().showMessage(f"The tutorial could not do that ({exc}).")
        if self.overlay is not None:
            self.overlay.raise_()
            self.overlay.mark_done()
        self._unhook()

    def next(self) -> None:
        if self.index >= len(self.steps) - 1:
            self.finish(True)
            return
        self.index += 1
        self._show()

    def back(self) -> None:
        if self.index == 0:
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


def fade_out_and_back(widget: QWidget) -> None:
    fade(widget, 1.0, 0.0, 450, then=lambda: fade(widget, 0.0, 1.0, 450))


def example_dots(panel) -> None:
    """Step 4: an example spread of traffic-light colours on the checks' dots (no part is loaded yet, so they would
    all be grey while the card talks about green, amber and red)."""
    from layerwise.ui.side_panel import _dot
    spread = (brand.OK, brand.WARN, brand.FAIL, brand.OK, brand.OK, brand.FAIL, brand.WARN, brand.OK, brand.FAIL, brand.OK)
    for (rid, status), col in zip(panel._rule_status.items(), spread):
        status.setPixmap(_dot(col))


def real_dots(panel) -> None:
    panel.set_results(panel._results, panel._combined)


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

    def example_findings():
        """Step 5 needs something in the list (Paul, 08/12/2026: "shows no findings"): the sample bracket, if nothing
        is loaded, with its findings fading in; it stays for the rest of the tour, and the fix tour uses it too."""
        if win.model is None:
            win.open_path(bracket_path())
            vp.reset_camera()
        fade_in(p.lst)

    def example_done():
        fade_out_and_back(p.lst)

    steps = [
        Step("What LayerWise does",
             "Open a part, see where it breaks the ten rules of printing, fix it, and print it. This tour shows you round "
             "the window; the next one fixes a part.", None, "centre"),
        Step("Open model",
             "STEP, STL, OBJ or 3MF, or drop a file anywhere on the window. STEP is the one the fixes need: the wizard "
             "edits faces, and a mesh has none.", lambda: p.btn_open),
        Step("Printer profile",
             "Layer height and nozzle set every threshold under them: the overhang angle, the bridge span, and the line "
             "widths the strength check counts in.", lambda: p.grp_profile),
        Step("The ten DfAM checks",
             "One row per rule with its traffic-light dot: green is clean, amber struggles, red fails (these are example "
             "colours until a part is loaded). Tick the ones Run Simulation should paint; leave 10 unticked unless you "
             "want wall thickness everywhere.", lambda: p.grp_checks,
             before=lambda: example_dots(p), after=lambda: real_dots(p)),
        Step("Findings",
             "Every finding in words, collated when there are many of a kind. Click one and the camera flies to it. "
             "Hover the model for a tip with the same words and a picture. These are the sample part's.",
             lambda: p.lst, before=example_findings, after=example_done),
        Step("The view",
             "Left-drag orbits, right-drag pans, the wheel zooms. Home resets the camera and W is wireframe.",
             lambda: vp, "left", before=remember_camera, try_text="Try it: drag in the view to orbit.",
             poll=camera_moved, pass_through=True),
        Step("The view cube",
             "Click a face to look from there, the arrows to step round, the house to reset.", _viewcube_rect(vp), "left",
             before=remember_camera, try_text="Try it: click a face of the cube.", poll=camera_moved,
             pass_through=True),
        Step("Colour the model by",
             "One check at a time, or all of them. Green is clean, amber is rough, red fails. Watch the model and the "
             "dots follow as the box cycles through a few checks. Orbit the view meanwhile if you like.",
             lambda: p.grp_colour, also=lambda: vp, before=demo.start, after=demo.stop, pass_through=True),
        Step("Orientation",
             "R turns the part with the rings, F lays a face on the plate, Auto-orient finds the least support, Reset "
             "goes back to as loaded. Every rotation re-seats the part and re-runs the checks.", lambda: p.grp_orient),
        Step("Run, preview, export",
             "Run Simulation paints every ticked check. Preview G-code slices with the bundled engine and pages through "
             "the layers. Export gives a report as HTML or PDF, a screenshot, or the STEP. Scan and fix appears here "
             "for STEP files.", _union(p.btn_run, p.btn_preview, p.btn_export)),
        Step("Menus and Help",
             "Orientation holds the rings, Lay on face, Auto-orient and Reset. View has the UI size and the theme. Help "
             "has the licence and both tours, any time.", lambda: win.menuBar(), "below"),
    ]
    return Tour(win, steps)


TIPS = (("x", 90.0), ("x", -90.0), ("y", 90.0), ("y", -90.0), ("x", 180.0))   # step 5's random tip


def fix_tour(win) -> Tour:
    p, vp = win.panel, win.viewport
    cam0 = {"pos": None}
    count = {"n": 0}

    def load_part():
        if vp.previewing:
            win.exit_preview()
        if win.wizard is not None and win.wizard.active:
            win.wizard.stop()
        path = bracket_path()
        if win.model is None or win.model.path != path:
            win.open_path(path)
        vp.reset_camera()

    def remember_camera():
        cam0["pos"] = np.asarray(vp.plotter.camera.position, dtype=float)

    def looked_under() -> bool:
        return float(vp.plotter.camera.position[2]) < 0.0

    def tip_the_part():
        """Step 5 (Paul, 08/12/2026: "the part should spawn in a random direction so when you click it the part lays
        back on the build plate"): a random tip that Auto-orient undoes; the signal count starts after it."""
        axis, deg = TIPS[np.random.randint(len(TIPS))]
        win._rotate_step(axis, deg)
        vp.reset_camera()
        count["n"] = 0
        win.modelTransformed.connect(_bump)

    def _bump():
        count["n"] += 1

    def re_oriented() -> bool:
        # a transform since the tip, or Auto-orient saying the tipped pose was already the best one
        return count["n"] >= 1 or win.statusBar().currentMessage().startswith("Already in the best orientation")

    def wizard_card():
        w = win.wizard
        return w.card if (w is not None and w.active) else None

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

    def preview_up() -> bool:
        return vp.previewing

    steps = [
        Step("Fix a part",
             "Let's attempt to fix a part now. The sample bracket fails nearly every check on purpose, and the repair "
             "wizard puts each one right. Would you like to try?", None, "centre", next_label="Yes", skip_label="No"),
        Step("The sample part",
             "A wall bracket as it would be moulded. The checks have run: nearly everything is red on purpose. Read "
             "the dots in the checks list and the findings under them.", lambda: vp, "left", before=load_part),
        Step("Look underneath",
             "Orbit under the part: the shelf that hangs out, the lip along the wall, the counterbore under the plate.",
             lambda: vp, "left", before=remember_camera, try_text="Try it: orbit until you see the underside.",
             poll=looked_under, pass_through=True),
        Step("Rotate with the rings",
             "Press Rotate (or R) and drag a ring to turn the part. It re-seats on the plate and every check re-runs; "
             "watch the colours change.", lambda: p.btn_rotate, also=lambda: vp,
             try_text="Try it: turn the part about any axis.", signal=win.modelTransformed,
             do_it=lambda: win._rotate_step("x", 90.0), pass_through=True, after=lambda: p.set_mode("")),
        Step("Lay on face",
             "Press Lay on face (or F) and click one of the highlighted faces to put it on the plate.",
             lambda: p.btn_lay, also=lambda: vp, try_text="Try it: lay the part on another face.",
             signal=win.modelTransformed, do_it=lambda: win._rotate_step("x", -90.0), pass_through=True,
             after=lambda: p.set_mode("")),
        Step("Auto-orient and Reset",
             "The part has been tipped over. Auto-orient finds the pose that needs the least support and re-seats the "
             "part. Reset goes back to the pose the file was loaded in: the wizard fixes the design, not the print "
             "pose.", _union(p.btn_auto, p.btn_reset), also=lambda: vp, before=tip_the_part,
             try_text="Try it: press Auto-orient and watch the part lie back down.", poll=re_oriented,
             do_it=win._auto_orient, pass_through=True),
        Step("Scan and fix",
             "The repair wizard. It queues every finding it can fix and flies to each one.", lambda: p.btn_fix,
             try_text="Try it: press Scan and fix.", signal=win.wizardStarted, do_it=win.scan_and_fix, pass_through=True),
        Step("The fix card",
             "The options are tabs, the star marks the recommended one, the blue solid is the fix drawn over the faint "
             "original, and the green line says whether the check clears. The numbers under the tabs are yours to "
             "change.", wizard_card, "left"),
        Step("Fix every finding",
             "Teardrop the horizontal holes, step the floating hole, chamfer under the fillet, straighten the drafted "
             "walls from the bottom edge, chamfer under the lip, square the round boss, teardrop the slot's ends. Apply "
             "to all similar does a whole kind at once.", wizard_card, "left", also=lambda: vp,
             try_text="Try it: Apply each one, or Apply to all similar.", poll=wizard_done, do_it=apply_all_remaining,
             pass_through=True),
        Step("Finish",
             "Finish writes the fixed STEP beside the original and gives you the change summary to mirror in your CAD.",
             wizard_card, "left", try_text="Try it: press Finish and choose what to export.", poll=wizard_closed,
             do_it=lambda: win.wizard.stop() if win.wizard else None, pass_through=True),
        Step("Preview G-code",
             "Slice the fixed part with the bundled engine. The slider pages through the layers; the toggles show walls, "
             "top and bottom, and infill.", lambda: p.btn_preview, try_text="Try it: press Preview G-code.",
             poll=preview_up, do_it=win.preview_gcode, pass_through=True),
        Step("Export",
             "One report as HTML or PDF with every check's picture and advice, a screenshot, or the fixed STEP.",
             lambda: p.btn_export),
        Step("That is the tour",
             "Both tours live in Help, and the sample part is under File > Open the sample part. Now open one of yours.",
             lambda: win.menuBar(), "below"),
    ]
    return Tour(win, steps)
