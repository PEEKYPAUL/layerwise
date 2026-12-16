"""Scan and fix: the wizard that walks every fixable finding, offers the options, previews and applies them.

Two parts. FixCard is the floating panel at the bottom-right of the viewport: the finding, the option tabs, the
option's numbers, the kernel's verdict and the buttons. FixWizard is the controller that owns the queue, the
undo stack and the change log, builds candidates through layerwise.fix, drives the viewport (camera, ghost
preview) and swaps the window's model on Apply. STEP only; the button that starts it only shows for STEP.

Flow (docs/ROADMAP.md, phase 1): queue = every flagged finding of checks 01, 02, 03, 05, 06 and 07 that carries fix geometry.
For each: fly to it, show the options, preview the chosen one as a solid over the ghosted original, say whether
the check would clear. Apply swaps the model and re-runs every check; Skip leaves it; Apply to all similar repeats
the choice over the rest of that kind; Undo pops the last applied solid; Finish writes name_fixed.step next to the
original and lists what changed.

Skip all similar leaves every remaining finding of that kind in one press, and Back / Forward walk the skips (Paul,
11/12/2026: "if you press skip by mistake you can go back to the previous scan and fix pane"): Back returns to the
finding skipped last, or to the first of a group that Skip all (or an Apply to all that refused some) left; Forward
skips it again. Like a browser's, the Forward history ends when something new is skipped or applied.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)

from layerwise import APP_NAME, brand
from layerwise.fix import Candidate, FixOption, Target, build_candidate, options_for, targets_from
from layerwise.fix.base import same_place
from layerwise.model import LoadedModel
from layerwise.rules import ALL_RULES, PrinterProfile
from layerwise.rules.base import run_rule

CARD_WIDTH = 400
WIZARD_RULES = ("01", "02", "03", "05", "06", "07")  # 01: round bosses and flared lips; 02: lips; holes; fillets; drafted walls


class FixCard(QFrame):
    optionChosen = Signal(str)
    paramsChanged = Signal()
    applyRequested = Signal()
    applyAllRequested = Signal()                 # first press: show them all and ask
    applyAllConfirmed = Signal()                 # the answer on the card
    applyAllCancelled = Signal()
    skipRequested = Signal()
    skipAllRequested = Signal()
    backRequested = Signal()
    forwardRequested = Signal()
    undoRequested = Signal()
    finishRequested = Signal()
    closeRequested = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("FixCard")
        self.setFixedWidth(CARD_WIDTH)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(6)

        head = QHBoxLayout()
        self.lbl_head = QLabel("Scan and Fix")
        self.lbl_head.setObjectName("CardHead")
        head.addWidget(self.lbl_head, 1)
        self.btn_close = QToolButton()
        self.btn_close.setText("✕")
        self.btn_close.setToolTip("Close Scan and Fix (Esc). Applied fixes stay; Finish writes them to a STEP file.")
        self.btn_close.clicked.connect(self.closeRequested.emit)
        head.addWidget(self.btn_close, 0)
        lay.addLayout(head)

        self.lbl_title = QLabel()
        self.lbl_title.setObjectName("CardTitle")
        self.lbl_title.setWordWrap(True)
        lay.addWidget(self.lbl_title)

        self.opt_row = QVBoxLayout()                 # rows of tabs: one row while the names fit (see _set_options)
        self.opt_row.setSpacing(4)
        self.opt_group = QButtonGroup(self)
        self.opt_group.setExclusive(True)
        self.opt_group.idClicked.connect(self._on_option)
        lay.addLayout(self.opt_row)
        self._opt_buttons: list[QPushButton] = []
        self._opt_ids: list[str] = []

        self.lbl_blurb = QLabel()
        self.lbl_blurb.setWordWrap(True)
        lay.addWidget(self.lbl_blurb)

        self.param_row = QHBoxLayout()
        self.param_row.setSpacing(6)
        lay.addLayout(self.param_row)
        self._spins: dict[str, QDoubleSpinBox] = {}

        # the same feature mirrored on the other side (Paul, 14/12/2026: "a tick box to apply to both sides"):
        # shown only when the finding has a mirror twin in the queue that offers the same option
        self.chk_twin = QCheckBox("Apply to its mirror twin too")
        self.chk_twin.setToolTip("The same feature, mirrored, is also flagged on the other side of the part. Ticked: "
                                 "Apply fixes both the same way.")
        self.chk_twin.hide()
        lay.addWidget(self.chk_twin)

        self.lbl_note = QLabel()
        self.lbl_note.setObjectName("Sub")
        self.lbl_note.setWordWrap(True)
        lay.addWidget(self.lbl_note)

        self.lbl_verdict = QLabel()
        self.lbl_verdict.setObjectName("Verdict")
        self.lbl_verdict.setWordWrap(True)
        lay.addWidget(self.lbl_verdict)

        row1 = QHBoxLayout()
        row1.setSpacing(6)
        self.btn_skip = QPushButton("Skip")
        self.btn_skip.setObjectName("Secondary")
        self.btn_skip.setToolTip("Leave this one as it is and move to the next finding.")
        self.btn_skip.clicked.connect(self.skipRequested.emit)
        self.btn_apply = QPushButton("Apply")
        self.btn_apply.setToolTip("Cut this fix into the model and re-run every check.")
        self.btn_apply.clicked.connect(self.applyRequested.emit)
        self.btn_all = QPushButton("Apply to all similar")
        self.btn_all.setObjectName("Secondary")
        self.btn_all.setToolTip("Apply this option, with these numbers, to every remaining finding of the same kind.")
        self.btn_all.clicked.connect(self.applyAllRequested.emit)
        self.btn_skip_all = QPushButton("Skip all similar")
        self.btn_skip_all.setObjectName("Secondary")
        self.btn_skip_all.setToolTip("Leave every remaining finding of this kind as it is. Back brings them back.")
        self.btn_skip_all.clicked.connect(self.skipAllRequested.emit)
        row1.addWidget(self.btn_skip, 0)
        row1.addWidget(self.btn_apply, 1)
        lay.addLayout(row1)
        # the two "all similar" buttons side by side under the single ones (Paul, 11/12/2026: a Skip all to go with
        # Apply to all); the row is only there when the queue holds more than one finding of this kind
        row_sim = QHBoxLayout()
        row_sim.setSpacing(6)
        row_sim.addWidget(self.btn_skip_all, 1)
        row_sim.addWidget(self.btn_all, 1)
        lay.addLayout(row_sim)

        # Apply to all asks first (Paul, 10/12/2026: "before you press that the user might be unsure which the apply
        # all applies to, so it would be good to show them all on the model"): the first press outlines every one
        # of them on the model and this row takes the place of the three buttons above. It is on the card, not in a
        # box over the view, so the model can be turned and looked at before answering.
        row_ask = QHBoxLayout()
        row_ask.setSpacing(6)
        self.btn_all_yes = QPushButton("Apply to all")
        self.btn_all_yes.setToolTip("Apply this fix to every finding outlined on the model.")
        self.btn_all_yes.clicked.connect(self.applyAllConfirmed.emit)
        self.btn_all_no = QPushButton("Cancel")
        self.btn_all_no.setObjectName("Secondary")
        self.btn_all_no.setToolTip("Go back to this one finding. Nothing is changed.")
        self.btn_all_no.clicked.connect(self.applyAllCancelled.emit)
        row_ask.addWidget(self.btn_all_yes, 1)
        row_ask.addWidget(self.btn_all_no, 0)
        lay.addLayout(row_ask)
        self.btn_all_yes.hide()
        self.btn_all_no.hide()
        self.asking = False

        row2 = QHBoxLayout()
        row2.setSpacing(6)
        self.btn_undo = QPushButton("Undo")
        self.btn_undo.setObjectName("Secondary")
        self.btn_undo.setToolTip("Put back the solid as it was before the last Apply.")
        self.btn_undo.clicked.connect(self.undoRequested.emit)
        self.btn_back = QPushButton("Back")
        self.btn_back.setObjectName("Secondary")
        self.btn_back.setToolTip("Go back to the finding you skipped last (after Skip all: to the first of them).")
        self.btn_back.clicked.connect(self.backRequested.emit)
        self.btn_fwd = QPushButton("Forward")
        self.btn_fwd.setObjectName("Secondary")
        self.btn_fwd.setToolTip("Skip it again and return to where you were before Back.")
        self.btn_fwd.clicked.connect(self.forwardRequested.emit)
        self.btn_finish = QPushButton("Finish...")
        self.btn_finish.setObjectName("Secondary")
        self.btn_finish.setToolTip("Write the fixed model to a STEP file next to the original and list what changed.")
        self.btn_finish.clicked.connect(self.finishRequested.emit)
        row2.addWidget(self.btn_back, 0)
        row2.addWidget(self.btn_fwd, 0)
        row2.addWidget(self.btn_undo, 0)
        row2.addStretch(1)
        row2.addWidget(self.btn_finish, 0)
        lay.addLayout(row2)
        self.apply_theme()

    # ---- content ---------------------------------------------------------------------------------
    def apply_theme(self) -> None:
        self.setStyleSheet(
            f"QFrame#FixCard {{ background: {brand.PAPER}; border: 1px solid {brand.TRACK}; border-radius: 6px; }}"
            f"QFrame#FixCard QLabel {{ background: transparent; }}"
            f"QFrame#FixCard QLabel#CardHead {{ color: {brand.BLUE}; font-weight: 700; letter-spacing: 1px; }}"
            f"QFrame#FixCard QLabel#CardTitle {{ font-weight: 700; font-size: 11pt; }}"
            f"QFrame#FixCard QToolButton {{ border: none; color: {brand.BLUE}; font-size: 13pt; background: transparent; }}"
            f"QFrame#FixCard QToolButton:hover {{ color: {brand.HEADING}; }}"
            f"QFrame#FixCard QPushButton:checked {{ background: {brand.NAVY}; color: white; }}")

    def show_target(self, index: int, total: int, target: Target, options: list[FixOption], chosen: str,
                    params: dict[str, float], n_similar: int, can_undo: bool, can_back: bool = False,
                    can_fwd: bool = False) -> None:
        self.end_ask()
        self.lbl_head.setText(f"SCAN AND FIX   ·   {index + 1} of {total}")
        self.lbl_title.setText(f"Check {target.rule_id}: {target.title}")
        self._set_options(options, chosen)
        opt = next((o for o in options if o.id == chosen), options[0] if options else None)
        self._set_option_text(opt, params)
        self.btn_apply.setEnabled(False)
        self.set_apply_all(n_similar)
        self.btn_all.setEnabled(False)
        self.btn_skip_all.setVisible(n_similar > 1)
        self.btn_skip_all.setText(f"Skip all {n_similar} similar")
        self.btn_skip.setEnabled(True)
        self.btn_undo.setEnabled(can_undo)
        self.btn_back.setEnabled(can_back)
        self.btn_fwd.setEnabled(can_fwd)
        self.show_verdict(None, busy=True)
        self._fit()

    def set_twin(self, where: str | None) -> None:
        """Offer the mirror twin (where it is, as words) or take the tick box away. The tick is kept from card to
        card: whoever wants both sides done wants it for the next pair too."""
        self.chk_twin.setVisible(where is not None)
        if where is not None:
            self.chk_twin.setText(f"Apply to its mirror twin too ({where})")
        self._fit()

    def twin_wanted(self) -> bool:
        return self.chk_twin.isVisible() and self.chk_twin.isChecked()

    def set_apply_all(self, n: int) -> None:
        """How many findings Apply to all would take the chosen option to (fewer than Skip all's count when the
        option is not there for every one of them: a join needs something under the face)."""
        self.btn_all.setVisible(n > 1)
        self.btn_all.setText(f"Apply to all {n} similar")

    def ask_all(self, n: int, what: str, how: str) -> None:
        """The second step of Apply to all: every one of the n is outlined on the model; say so and ask."""
        self.asking = True
        self.lbl_verdict.setText(f"All {n} are outlined on the model: turn it and look. Apply {what} to all {n}? {how}")
        self.lbl_verdict.setStyleSheet(f"color: {brand.BLUE}; font-weight: 600;")
        for b in (self.btn_skip, self.btn_apply, self.btn_all, self.btn_skip_all):
            b.hide()
        self.btn_all_yes.setText(f"Apply to all {n}")
        self.btn_all_yes.show()
        self.btn_all_no.show()
        for w in (*self._opt_buttons, *self._spins.values()):
            w.setEnabled(False)
        self._fit()

    def end_ask(self) -> None:
        if not self.asking:
            return
        self.asking = False
        self.btn_all_yes.hide()
        self.btn_all_no.hide()
        for b in (self.btn_skip, self.btn_apply):
            b.show()
        self.btn_all.show()
        self.btn_skip_all.show()
        for w in (*self._opt_buttons, *self._spins.values()):
            w.setEnabled(True)

    def show_done(self, n_applied: int, can_undo: bool, can_back: bool = False, can_fwd: bool = False) -> None:
        self.end_ask()
        self.lbl_head.setText("SCAN AND FIX   ·   done")
        self.lbl_title.setText("Nothing left to fix on checks 01, 02, 03, 05, 06 and 07.")
        self._set_options([], "")
        self.lbl_blurb.setText(f"{n_applied} fix{'es' if n_applied != 1 else ''} applied. Finish writes the fixed model to a "
                               "STEP file next to the original and lists the changes." if n_applied
                               else "Nothing was changed. Close the wizard when you are done.")
        self._set_params([], {})
        self.lbl_note.setText("")
        self.lbl_note.setVisible(False)
        self.lbl_verdict.setText("")
        self.btn_apply.setEnabled(False)
        self.btn_all.setVisible(False)
        self.btn_skip_all.setVisible(False)
        self.btn_skip.setEnabled(False)
        self.btn_undo.setEnabled(can_undo)
        self.btn_back.setEnabled(can_back)
        self.btn_fwd.setEnabled(can_fwd)
        self._fit()

    def show_verdict(self, cand: Candidate | None, busy: bool = False) -> None:
        if busy:
            self.lbl_verdict.setText("Building the preview...")
            self.lbl_verdict.setStyleSheet(f"color: {brand.GREY};")
            self.btn_apply.setEnabled(False)
            self.btn_all.setEnabled(False)
            return
        if cand is None:
            self.lbl_verdict.setText("")
            return
        if not cand.ok:
            self.lbl_verdict.setText(cand.verdict)
            self.lbl_verdict.setStyleSheet(f"color: {brand.FAIL};")
        elif cand.passes:
            self.lbl_verdict.setText("✔  " + cand.verdict)
            self.lbl_verdict.setStyleSheet(f"color: {brand.OK}; font-weight: 600;")
        else:
            self.lbl_verdict.setText("●  " + cand.verdict)
            self.lbl_verdict.setStyleSheet(f"color: {brand.WARN}; font-weight: 600;")
        self.btn_apply.setEnabled(cand.ok)
        self.btn_all.setEnabled(cand.ok)
        self._fit()

    def params(self) -> dict[str, float]:
        return {k: float(sb.value()) for k, sb in self._spins.items()}

    # ---- internals -------------------------------------------------------------------------------
    def _fit(self) -> None:
        """Size the card to its content. Labels wrap at the card's width, so the height comes from the
        layout's height-for-width, not from sizeHint (which would ignore the wrapping)."""
        lay = self.layout()
        lay.activate()
        h = lay.heightForWidth(CARD_WIDTH) if lay.hasHeightForWidth() else lay.sizeHint().height()
        self.setFixedHeight(max(h, lay.sizeHint().height()))
        self.reposition()

    @staticmethod
    def _drop(w: QWidget) -> None:
        """Remove a widget now, not when the event loop gets to it, so it never paints under its replacement."""
        w.hide()
        w.setParent(None)
        w.deleteLater()

    def _set_options(self, options: list[FixOption], chosen: str) -> None:
        for b in self._opt_buttons:
            self.opt_group.removeButton(b)
            self._drop(b)
        while self.opt_row.count():
            row = self.opt_row.takeAt(0).layout()
            if row is not None:
                while row.count():
                    row.takeAt(0)
                row.deleteLater()
        self._opt_buttons = []
        self._opt_ids = []
        # The tabs sit side by side while their names fit the card, and go onto a second row when they do not: a
        # cantilever with something under it has three ("Wedge underneath", "Join to the feature below", "Custom
        # support", 0.6.14), and squeezed into one row each lost its first and last letters.
        room = CARD_WIDTH - 28
        row, used = None, 0
        for i, o in enumerate(options):
            b = QPushButton(o.label + ("  ★" if o.recommended else ""), self)
            b.setCheckable(True)
            b.setObjectName("Secondary")
            b.setToolTip("Recommended" if o.recommended else "")
            b.setChecked(o.id == chosen)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.opt_group.addButton(b, i)
            b.ensurePolished()
            w = b.sizeHint().width()
            if row is None or used + 4 + w > room:
                row = QHBoxLayout()
                row.setSpacing(4)
                self.opt_row.addLayout(row)
                used = -4
            row.addWidget(b)
            used += 4 + w
            self._opt_buttons.append(b)
            self._opt_ids.append(o.id)

    def _set_option_text(self, opt: FixOption | None, params: dict[str, float]) -> None:
        if opt is None:
            self.lbl_blurb.setText("No automatic fix for this shape yet. Skip it.")
            self._set_params([], {})
            self.lbl_note.setText("")
            self.lbl_note.setVisible(False)
            return
        self.lbl_blurb.setText(opt.blurb)
        self._set_params(opt.params, params)
        self.lbl_note.setText(opt.note)
        self.lbl_note.setVisible(bool(opt.note))
        self._fit()

    def _set_params(self, defs, values: dict[str, float]) -> None:
        while self.param_row.count():
            item = self.param_row.takeAt(0)
            w = item.widget()
            if w is not None:
                self._drop(w)
        self._spins = {}
        for p in defs:
            lab = QLabel(p.label)
            sb = QDoubleSpinBox()
            sb.setRange(p.lo, p.hi)
            sb.setSingleStep(p.step)
            sb.setDecimals(p.decimals)
            sb.setSuffix(p.suffix)
            sb.setValue(float(values.get(p.key, p.value)))
            sb.setKeyboardTracking(False)
            sb.setFixedWidth(110)
            sb.valueChanged.connect(lambda _v: self.paramsChanged.emit())
            self.param_row.addWidget(lab, 0)
            self.param_row.addWidget(sb, 0)
            self._spins[p.key] = sb
        self.param_row.addStretch(1)

    def _on_option(self, idx: int) -> None:
        if 0 <= idx < len(self._opt_ids):
            self.optionChosen.emit(self._opt_ids[idx])

    def reposition(self) -> None:
        p = self.parentWidget()
        if p is None:
            return
        self.move(max(12, p.width() - self.width() - 12), max(12, p.height() - self.height() - 12))
        self.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.reposition()


class FixWizard(QObject):
    """The controller. One per run; the window creates it on Scan and fix and drops it on close."""
    closed = Signal()

    def __init__(self, window) -> None:
        super().__init__(window)
        self.win = window
        self.viewport = window.viewport
        self.card = FixCard(self.viewport)
        self.viewport.fix_card = self.card
        self.viewport.refresh_overlays()
        self._rules = {r.id: r for r in ALL_RULES if r.id in WIZARD_RULES}
        self._results = {}
        self.queue: list[Target] = []
        self.index = 0
        self.skipped: set[tuple] = set()
        # Dealt with and not to be offered again: skipped, refused, or applied by an option that leaves the check
        # flagged on purpose. Matched by PLACE as well as by key, because a key is the finding's centre and another
        # fix can move it: squaring the boss shifted the centre of the hole through it 1.8 mm along its axis, and
        # Oversize moved it back, so the oversized hole came round again (the tutorial walk, 09/12/2026).
        self._dealt: list[Target] = []
        # What Back and Forward walk: each entry is the findings one press left as they are (one for Skip, the lot
        # for Skip all, the refused ones of an Apply to all). Back takes the newest group out of the dealt-with
        # set again and shows its first finding; Forward puts it back.
        self._back: list[list[Target]] = []
        self._fwd: list[list[Target]] = []
        self.undo: list[tuple[LoadedModel, str, Target | None]] = []   # (model before, log line, target marked dealt with)
        self.log: list[str] = []
        self._choice: dict[str, str] = {}                     # kind -> option id last chosen
        self._prebuilt: dict[tuple, Candidate] = {}           # previews built ahead on another core, by
        self._pending: dict[tuple, dict] = {}                 # (model uid, finding, option, numbers); and in the making
        self._params: dict[tuple[str, str], dict[str, float]] = {}
        self._cache: dict[tuple, Candidate] = {}
        self._options: list[FixOption] = []
        self._active = False
        c = self.card
        c.optionChosen.connect(self._on_option)
        c.paramsChanged.connect(self._on_params)
        c.applyRequested.connect(self.apply)
        c.applyAllRequested.connect(self.preview_all)
        c.applyAllConfirmed.connect(self.apply_all)
        c.applyAllCancelled.connect(self._show_current)
        c.skipRequested.connect(self.skip)
        c.skipAllRequested.connect(self.skip_all)
        c.backRequested.connect(self.back)
        c.forwardRequested.connect(self.forward)
        c.undoRequested.connect(self.undo_last)
        c.finishRequested.connect(self.finish)
        c.closeRequested.connect(self.stop)

    # ---- lifecycle -------------------------------------------------------------------------------
    @property
    def active(self) -> bool:
        return self._active

    @property
    def profile(self) -> PrinterProfile:
        return self.win.panel.profile()

    def start(self) -> None:
        self._active = True
        self.card.show()
        self._rebuild_queue()
        self.index = 0
        self._show_current()

    def stop(self) -> None:
        if not self._active:
            return
        self._active = False
        ahead = getattr(self.win, "_ahead", None)
        if ahead is not None:
            ahead.cancel_all()
        self._prebuilt, self._pending = {}, {}
        self.viewport.clear_candidate()
        self.viewport.clear_highlight()
        self.card.hide()
        self.viewport.fix_card = None
        self.viewport.refresh_overlays()
        self.card.deleteLater()
        self.win.statusBar().showMessage(
            f"Scan and Fix closed: {len(self.log)} fix{'es' if len(self.log) != 1 else ''} applied. Compare (C) "
            "shows what changed against the original." if self.log else "Scan and Fix closed.")
        self.closed.emit()

    # ---- the queue -------------------------------------------------------------------------------
    def _rebuild_queue(self) -> None:
        model = self.win.model
        profile = self.profile
        self._results = {rid: run_rule(rule, model, profile) for rid, rule in self._rules.items()}
        self._refilter()
        self._cache.clear()

    def _refilter(self) -> None:
        """The queue from the checks as they stand: what is flagged and not dealt with. (Skipping and going back
        change only the dealt-with set, so the checks are not run again and the built previews are kept.)"""
        self.queue = [t for t in targets_from(self._results) if not self._is_dealt(t)]

    def _is_dealt(self, t: Target) -> bool:
        if t.key in self.skipped:
            return True
        for s in self._dealt:
            if s.rule_id == t.rule_id and s.kind == t.kind:
                try:
                    if same_place(s, t.data):
                        return True
                except Exception:
                    pass
        return False

    def _deal(self, t: Target) -> None:
        self.skipped.add(t.key)
        self._dealt.append(t)

    def _undeal(self, t: Target) -> None:
        self.skipped.discard(t.key)
        self._dealt = [s for s in self._dealt if s is not t]

    def _index_of(self, t: Target) -> int | None:
        """Where a finding sits in the queue now: by its key, else by its place (a fix elsewhere can move a centre)."""
        for i, x in enumerate(self.queue):
            if x.key == t.key:
                return i
        for i, x in enumerate(self.queue):
            if x.rule_id == t.rule_id and x.kind == t.kind:
                try:
                    if same_place(t, x.data):
                        return i
                except Exception:
                    pass
        return None

    def _current(self) -> Target | None:
        if not self.queue:
            return None
        self.index = max(0, min(self.index, len(self.queue) - 1))
        return self.queue[self.index]

    def _n_similar(self, target: Target) -> int:
        return sum(1 for t in self.queue if t.kind == target.kind)

    def _with_option(self, target: Target, oid: str) -> list[Target]:
        """The queued findings of this kind that offer this option. Every kind but one offers the same options on
        all its findings; a cantilever offers the wedge where it has an edge to stand on and the join where
        something stands under it."""
        same = [t for t in self.queue if t.kind == target.kind]
        if target.kind != "cantilever":
            return same
        return [t for t in same if any(o.id == oid for o in options_for(t, self.profile))]

    def _show_current(self) -> None:
        t = self._current()
        if t is None:
            self.viewport.clear_candidate()
            self.viewport.clear_highlight()
            self.card.show_done(len(self.log), bool(self.undo), bool(self._back), bool(self._fwd))
            return
        self._options = options_for(t, self.profile)
        chosen = self._choice.get(t.kind)
        if chosen not in {o.id for o in self._options}:
            chosen = next((o.id for o in self._options if o.recommended), self._options[0].id if self._options else "")
            self._choice[t.kind] = chosen
        opt = self._opt(chosen)
        params = self._start_params(t, opt)
        self.card.show_target(self.index, len(self.queue), t, self._options, chosen, params,
                              self._n_similar(t), bool(self.undo), bool(self._back), bool(self._fwd))
        self.card.set_apply_all(len(self._with_option(t, chosen)))
        self._show_twin(t, chosen)
        f = t.finding
        if t.kind == "bridge":
            direction, radius = self._bridge_view(t)
            # aim a little right of and below the bridge, so it sits up and left of the card with its corners in view
            right = np.cross(-direction, np.array([0.0, 0.0, 1.0]))
            right = right / max(float(np.linalg.norm(right)), 1e-9)
            aim = np.asarray(f.centroid, dtype=float) + 0.5 * radius * right - np.array([0.0, 0.0, 0.45 * radius])
            self.viewport.focus_on(f.triangles, aim, f.lines, direction=direction, radius=radius,
                                   severity=f.severity, exact=True)
        else:
            self.viewport.focus_on(f.triangles, f.centroid, f.lines, direction=self._view_dir(t),
                                   radius=self._view_radius(t), severity=f.severity)
        self._preview()

    def _bridge_view(self, t: Target):
        """Where to look at a bridge from, and how big to frame it: square on to the opening and a little below, as
        it is drawn (Paul's sketch, 10/12/2026), because looking straight up at the ceiling shows a 2.5 mm strip and
        the corners edge on. A housing has walls behind walls, so each side is tried with a ray from the middle of
        the opening and the first with a clear line to where the camera would sit wins (the outside of the part
        first, then the other side, then each from further underneath). With no clear line the camera comes in to
        just short of whatever is in the way on the clearest side."""
        model = self.win.model
        across = np.asarray(t.data["across"], dtype=float)
        centre = np.asarray(t.data["center"], dtype=float)
        radius = float(t.data["span"]) / 2.0 + 2.0
        if float(across[:2] @ (centre - model.mesh.bounds.mean(axis=0))[:2]) < 0:
            across = -across
        dirs = []
        for dz in (-0.25, -0.9):
            for side in (1.0, -1.0):
                d = side * across + np.array([0.0, 0.0, dz])
                dirs.append(d / np.linalg.norm(d))
        try:
            half = np.radians(float(self.viewport.plotter.camera.view_angle) / 2.0)
            need = max(radius / np.tan(half) * 1.8, 2.5 * radius)
            eye = centre - np.array([0.0, 0.0, 1.5])                    # in the opening, just under the ceiling
            free = np.full(len(dirs), np.inf)
            hits, rays, _ = model.mesh.ray.intersects_location(np.tile(eye, (len(dirs), 1)), np.array(dirs),
                                                               multiple_hits=False)
            for p, i in zip(hits, rays):
                free[i] = min(free[i], float(np.linalg.norm(p - eye)))
        except Exception:
            return dirs[0], radius
        for d, clear in zip(dirs, free):
            if clear >= need:
                return d, radius
        # No side has the full distance: take the first that still fits the whole opening in the view from just
        # short of what is in the way (inside the cell between two walls), else the clearest
        fits = (radius - 2.0) / np.tan(half) / 0.85
        best = next((i for i, clear in enumerate(free) if clear >= fits), int(np.argmax(free)))
        near = 0.85 * float(free[best])
        return dirs[best], max(min(radius, near * np.tan(half) / 1.8), 3.0)

    @staticmethod
    def _view_radius(t: Target) -> float | None:
        """How big the thing is for framing: a floating hole's finding owns the whole through-hole, which would
        push the camera far away, so frame the bore instead."""
        if t.kind == "floating hole" and t.data.get("bore_r"):
            return max(3.0 * float(t.data["bore_r"]), 12.0)
        if t.kind == "cantilever":
            # the face and the wall under it, as far down as the wedge will reach, or as the feature a join
            # would land on when that is further
            r = 2.0 * float(t.data["width"]) + (float(t.data["f_hi"]) - float(t.data["f_lo"])) / 2.0
            below = t.data.get("below")
            return max(r, 0.75 * float(below["gap"]) + float(t.data["width"])) if below else r
        return None

    def _view_dir(self, t: Target):
        """Where the camera should look from: along a horizontal hole (a little from above), up at a floating one,
        and straight at a fillet (the way its faces point)."""
        if t.kind == "horizontal hole":
            d = np.asarray(t.data["axis"], dtype=float).copy()
            d[2] = 0.45
            return d
        if t.kind == "floating hole":
            return np.array([0.6, -0.6, -0.9])
        if t.kind == "cantilever":
            # from in front of the shelf, to one side and below: the underside, the wall under it and the wedge's
            # slope between them all show (straight up at the face, the wedge is one flat colour)
            return (0.8 * np.asarray(t.data["out"], dtype=float) + 0.5 * np.asarray(t.data["axis"], dtype=float)
                    + np.array([0.0, 0.0, -0.7]))
        tris = t.finding.triangles
        if tris is not None and len(tris) and self.win.model is not None:
            n = self.win.model.mesh.face_normals[np.asarray(tris, dtype=np.int64)].mean(axis=0)
            if np.linalg.norm(n) > 1e-6:
                n = n / np.linalg.norm(n)
                axis = t.data.get("axis") if isinstance(t.data, dict) else None
                if axis is not None:
                    n = n + 0.7 * np.asarray(axis, dtype=float)      # a little along the fillet, so its profile shows
                return n
        return None

    def _start_params(self, t: Target, opt: FixOption | None) -> dict[str, float]:
        """The numbers a card opens with: the last ones used for this kind of fix (an Extra of 0.3 carries from
        hole to hole), unless the option fits its numbers to each target, as a bridge's corners do to its walls
        (Paul's filter housing, 10/12/2026: the 175 mm opening's 40 mm at 32° turned up on the next window)."""
        if opt is None:
            return {}
        if opt.fitted:
            return dict(opt.defaults())
        return dict(self._params.get((t.kind, opt.id), opt.defaults()))

    def _opt(self, oid: str) -> FixOption | None:
        return next((o for o in self._options if o.id == oid), None)

    # ---- preview ---------------------------------------------------------------------------------
    def _candidate(self, target: Target, opt: FixOption, params: dict[str, float], box=None) -> Candidate:
        """Build (or fetch) the candidate for one option. The kernel work runs in the fix engine's worker process
        behind a please-wait box, so the window keeps painting and the box can cancel (Paul, 29/10/2026); if the
        engine cannot start, the build runs here under the wait cursor as before. A `box` passed in (Apply to all)
        is shared across the run and left open for the caller to close."""
        key = (target.key, opt.id, tuple(sorted(params.items())))
        c = self._cache.get(key)
        if c is not None:
            return c
        # built ahead, on another core, while the last card was being read? (or being built there right now:
        # then that one is waited for, not started again here)
        ahead = (self.win.model.uid, target.key, opt.id, tuple(sorted(params.items())))
        c = self._prebuilt.pop(ahead, None)
        task = self._pending.pop(ahead, None)
        if c is None and task is not None and not task["dead"]:
            from layerwise.ui.please_wait import PleaseWait
            own = box is None
            wait_box = PleaseWait(self.win, f"{opt.label} on {target.title}") if own else box
            ok = self.win.background_engine().wait(task, tick=wait_box.tick)
            if own:
                wait_box.done_ok() if ok else wait_box.accept()
            c = task.get("candidate") if ok else None
        if c is not None and (c.ok or c.error):
            self._cache[key] = c
            return c
        c = None
        # an option that only adds bodies (a custom support) does no kernel work on the part and meshes only what
        # it adds: a fraction of a second, done here; the engine would load and mesh the whole part again for it
        engine = None if opt.bodies else self.win.fix_engine()
        if engine is not None:
            from layerwise.ui.please_wait import PleaseWait
            own = box is None
            if own:
                box = PleaseWait(self.win, f"{opt.label} on {target.title}")
            try:
                mine = list(self._rules)
                c = engine.run(self.win.model, target, opt, params, target.rule_id, self.profile, tick=box.tick,
                               trail=mine + [r for r in self.win.panel.enabled_rules() if r not in mine])
            except Exception as exc:
                c = None
                self.win.statusBar().showMessage(f"The fix engine is not available ({exc}); working in the window instead.")
            finally:
                if own:
                    box.done_ok() if (c is not None and c.error != "cancelled") else box.accept()
            if c is not None and c.error == "cancelled":
                return c                                     # not cached: the user may try again
        if c is None:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                c = build_candidate(self.win.model, target, opt, params, self._rules[target.rule_id], self.profile,
                                    self._results.get(target.rule_id))
            finally:
                QApplication.restoreOverrideCursor()
        self._cache[key] = c
        return c

    def _preview(self) -> None:
        t = self._current()
        opt = self._opt(self._choice.get(t.kind, "")) if t else None
        if t is None or opt is None:
            self.viewport.clear_candidate()
            self.card.show_verdict(None)
            return
        self.card.show_verdict(None, busy=True)
        QApplication.processEvents()
        # Fit the card again now its new tabs and number boxes have been laid out: sized before that, it came out
        # two or three lines short and the description was cut off until the verdict arrived, which is twenty
        # seconds on a quarter-million-triangle part (the built app's own picture of the wedge card, 11/12/2026)
        self.card._fit()
        QApplication.processEvents()
        params = self.card.params() or opt.defaults()
        self._params[(t.kind, opt.id)] = params
        c = self._candidate(t, opt, params)
        if c.ok:
            self.viewport.show_candidate(c.model.mesh)
            self._work_ahead(c)
        else:
            self.viewport.clear_candidate()
        if t.kind == "bridge":
            # the corners outlined over the preview: they sit in front of walls of the same colour
            from layerwise.fix import bridges
            f = t.finding
            self.viewport.highlight(f.triangles, None, f.lines, severity=f.severity,
                                    accent=bridges.outline(t, opt.id, params))
        elif t.kind == "cantilever":
            # a custom support outlined over the preview: a block of the part's own colour, a layer clear of it
            # (and the outline taken off again when another option is picked)
            from layerwise.fix import supports
            f = t.finding
            self.viewport.highlight(f.triangles, None, f.lines, severity=f.severity,
                                    accent=supports.outline(self.win.model, c.model) if opt.id == "support" and c.ok else None)
        self.card.show_verdict(c)

    # ---- working ahead on other cores (fix/engine.py BackgroundEngine) ----------------------------
    AHEAD = 2      # how many cards ahead of the one on screen are prepared

    def _work_ahead(self, c: Candidate, depth: int = 0) -> None:
        """A preview is on the card and the user is reading it. Meanwhile, on other cores: run every check on the
        previewed model (so Apply does not have to), then build the preview of the card that Apply would bring
        up; and when that is built, the same for it, AHEAD cards deep. All of it is a guess; whatever is asked
        for next either finds it ready, waits for the rest of it, or goes the ordinary way.

        (The card Skip would bring up is not prepared: it took the worker from the Apply guess, which is the one
        that is nearly always wanted. Measured on the trim, 14/12/2026.)"""
        if getattr(c, "_ahead", False):
            return                                       # already being worked on, as a guess further back
        c._ahead = True
        bg = self.win.background_engine()
        if bg is None:
            return
        if depth == 0:
            bg.cancel_all()                              # the card has moved on some other way: older guesses are stale
            self._pending = {}
        c._depth = depth
        profile = self.profile
        if len(self._prebuilt) > 6:
            self._prebuilt = {}
        from layerwise.rules.base import result_key
        mine = list(self._rules)
        rids = mine + [r for r in self.win.panel.enabled_rules() if r not in mine]

        def seed(rid, res, model=c.model) -> None:
            model.cache.setdefault(result_key(rid, profile), res)

        fix = self.win.fix_engine()
        if depth == 0 and fix is not None and fix.then(c.model, lambda: self._build_ahead(c, profile), need=mine):
            self.win.background_engine()                 # (its timer takes the fix engine's trailing checks in)
            return                                       # the engine that made it is running its checks already
        bg.checks(c.model, rids, profile, seed, lambda: self._build_ahead(c, profile))

    def _build_ahead(self, c: Candidate, profile: PrinterProfile) -> None:
        """The checks on the previewed model are in: the card Apply would bring up is the next finding on it."""
        if not self._active:
            return
        from layerwise.rules.base import result_key
        results = {rid: c.model.cache.get(result_key(rid, profile)) for rid in self._rules}
        if any(r is None for r in results.values()):
            return
        gone = None if c.passes else c.target            # applied and still flagged by design: dealt with

        def left(x: Target) -> bool:
            if self._is_dealt(x):
                return False
            if gone is not None and x.rule_id == gone.rule_id and x.kind == gone.kind:
                try:
                    return not same_place(gone, x.data)
                except Exception:
                    return True
            return True

        queue = [x for x in targets_from(results) if left(x)]
        if queue:
            self._queue_ahead(c.model, queue[min(self.index, len(queue) - 1)], profile, getattr(c, "_depth", 0))

    def _queue_ahead(self, model, target: Target, profile: PrinterProfile, depth: int = 0) -> None:
        opts = options_for(target, profile)
        chosen = self._choice.get(target.kind)
        opt = next((o for o in opts if o.id == chosen), None) or next((o for o in opts if o.recommended), None)
        if opt is None or opt.bodies:                    # a support is built in a blink where it is asked for
            return
        params = self._start_params(target, opt)
        key = (model.uid, target.key, opt.id, tuple(sorted(params.items())))
        if key in self._prebuilt or key in self._pending:
            return
        bg = self.win.background_engine()
        if bg is None:
            return

        def done(cand, key=key) -> None:
            self._pending.pop(key, None)
            if cand is not None:
                self._prebuilt[key] = cand
                if cand.ok and self._active and depth + 1 < self.AHEAD:
                    self._work_ahead(cand, depth + 1)        # and the card after that one

        self._pending[key] = bg.build(model, target, opt, params, target.rule_id, profile, done)

    # ---- the mirror twin ---------------------------------------------------------------------------
    TWIN_AREA = 0.05      # a twin is the same size to within this fraction
    TWIN_OFF = 0.3        # mm its centre may be out in the two directions it is NOT mirrored along
    TWIN_APART = 1.0      # mm it must be away along the one it is

    def _twin_of(self, t: Target, oid: str) -> Target | None:
        """The same feature mirrored on the other side of the part, if it is in the queue too and offers this
        option: a finding of the same kind and size whose centre differs from this one's along one axis only
        (left and right of a part's middle, or front and back, or above and below)."""
        a = np.asarray(t.data["center"], dtype=float)
        area = float(t.finding.area_mm2 or 0.0)
        best = None
        for x in self.queue:
            if x is t or x.kind != t.kind or x.rule_id != t.rule_id or x.key == t.key:
                continue
            xa = float(x.finding.area_mm2 or 0.0)
            if area <= 0 or abs(xa - area) > self.TWIN_AREA * area:
                continue
            d = np.abs(np.asarray(x.data["center"], dtype=float) - a)
            along = int(np.argmax(d))
            if d[along] < self.TWIN_APART or float(np.delete(d, along).max()) > self.TWIN_OFF:
                continue
            if not any(o.id == oid for o in options_for(x, self.profile)):
                continue
            if best is None or d[along] < best[0]:
                best = (float(d[along]), along, x)
        self._twin_axis = None if best is None else best[1]
        return None if best is None else best[2]

    def _show_twin(self, t: Target, oid: str) -> None:
        twin = self._twin_of(t, oid)
        if twin is None:
            self.card.set_twin(None)
            return
        gap = abs(float(twin.data["center"][self._twin_axis]) - float(t.data["center"][self._twin_axis]))
        self.card.set_twin(f"{gap:.0f} mm away along {'XYZ'[self._twin_axis]}")

    def _on_option(self, oid: str) -> None:
        t = self._current()
        if t is None:
            return
        self._choice[t.kind] = oid
        opt = self._opt(oid)
        params = self._start_params(t, opt)
        self.card._set_option_text(opt, params)
        t = self._current()
        if t is not None:
            self.card.set_apply_all(len(self._with_option(t, oid)))
            self._show_twin(t, oid)
        self._preview()

    def _on_params(self) -> None:
        self._preview()

    # ---- actions ---------------------------------------------------------------------------------
    applied = Signal()           # a fix landed (the tutorial listens)

    def _apply_candidate(self, c: Candidate, rerun: bool = True) -> bool:
        """Swap the fixed solid in. `rerun` False (a run of fixes) leaves the window's checks for the end."""
        if not c.ok:
            return False
        # An option that leaves the check flagged on purpose (Oversize: the hole is still horizontal, just one that
        # prints to size) is still dealt with: mark it so the rebuilt queue moves on. Without this the same hole
        # came straight back, Apply grew it 0.2 mm a press and Apply to all ran 145 times on two holes (Paul, 09/12/2026).
        handled = None if c.passes else c.target
        self.undo.append((self.win.model, f"{c.target.title} at {c.target.where}: {c.option.describe(c.params)}", handled))
        self.log.append(self.undo[-1][1])
        if handled is not None:
            self._deal(handled)
        self._fwd.clear()                              # something new happened: the Forward history ends here
        self.win.drain_engines()                       # the checks an engine has already run on this model
        self.win.replace_model(c.model, rerun=rerun)
        self._rebuild_queue()
        self.applied.emit()
        return True

    def apply(self) -> None:
        t = self._current()
        opt = self._opt(self._choice.get(t.kind, "")) if t else None
        if t is None or opt is None:
            return
        params = self.card.params() or opt.defaults()
        twin = self._twin_of(t, opt.id) if self.card.twin_wanted() else None
        c = self._candidate(t, opt, params)
        if self._apply_candidate(c):
            self.win.statusBar().showMessage(f"Applied: {self.log[-1]}")
            if twin is not None:
                # the same fix on the mirrored feature: found again in the checks as they stand now
                i = self._index_of(twin)
                x = self.queue[i] if i is not None else None
                o = next((y for y in options_for(x, self.profile) if y.id == opt.id), None) if x is not None else None
                c2 = self._candidate(x, o, params if not o.fitted else o.defaults()) if o is not None else None
                if c2 is not None and self._apply_candidate(c2):
                    self.win.statusBar().showMessage(f"Applied to both: {self.log[-2]}  and its mirror twin.")
                else:
                    self.win.statusBar().showMessage(
                        f"Applied: {self.log[-1]}. Its mirror twin was left: "
                        + (c2.verdict if c2 is not None else "it is no longer flagged the same way."))
        self._show_current()

    def preview_all(self) -> None:
        """The first press of Apply to all: outline every finding it would touch, pull the camera back until they
        are all in view, and ask on the card. Nothing is changed until the answer; the model can be turned
        meanwhile. (apply_all itself, called directly, still applies straight away: the tutorial's "Do it for me"
        and the tests use it.)"""
        t = self._current()
        opt = self._opt(self._choice.get(t.kind, "")) if t else None
        if t is None or opt is None:
            return
        similar = self._with_option(t, opt.id)
        params = self.card.params() or opt.defaults()
        tris = [np.asarray(x.finding.triangles, dtype=np.int64) for x in similar
                if x.finding.triangles is not None and len(x.finding.triangles)]
        lines = [np.asarray(x.finding.lines, dtype=float).reshape(-1, 2, 3) for x in similar
                 if x.finding.lines is not None and len(x.finding.lines)]
        accent = []
        if t.kind == "bridge":
            from layerwise.fix import bridges
            for x in similar:
                o = next((y for y in options_for(x, self.profile) if y.id == opt.id), None)
                if o is not None:
                    accent.append(bridges.outline(x, o.id, params if x.key == t.key else o.defaults()))
        centres = np.array([np.asarray(x.data["center"], dtype=float) for x in similar])
        middle = centres.mean(axis=0)
        radius = float(np.linalg.norm(centres - middle, axis=1).max()) + 15.0
        all_tris = np.unique(np.concatenate(tris)) if tris else None
        all_lines = np.vstack(lines) if lines else None
        severity = max(x.finding.severity for x in similar)
        self.viewport.clear_candidate()
        self.viewport.focus_on(all_tris, middle, all_lines, direction=None, radius=radius, severity=severity)
        self.viewport.highlight(all_tris, None, all_lines, severity=severity,
                                accent=np.vstack(accent) if accent else None)
        how = ("Each takes the numbers fitted to its own opening." if opt.fitted else
               "Each gets the numbers shown above." if opt.params else "")
        self.card.ask_all(len(similar), opt.label, how)
        self.win.statusBar().showMessage(
            f"{len(similar)} findings outlined on the model. Turn it to look, then Apply to all {len(similar)} or Cancel "
            "on the card.")

    def apply_all(self) -> None:
        t = self._current()
        opt = self._opt(self._choice.get(t.kind, "")) if t else None
        if t is None or opt is None:
            return
        kind, oid = t.kind, opt.id
        params = self.card.params() or opt.defaults()
        total = len(self._with_option(t, oid))
        from layerwise.ui.please_wait import PleaseWait
        box = PleaseWait(self.win, f"{opt.label} on {total} finding{'s' if total != 1 else ''}")
        n = 0
        left: list[str] = []                       # refused (a feature behind, or the kernel): skipped, the run goes on
        left_targets: list[Target] = []            # the same findings, for Back to return to
        cancelled = False
        self.viewport.clear_candidate()
        try:
            for _ in range(200):
                # the next finding of this kind that HAS this option (a join is only there where something stands
                # under the face: the ones without it stay in the queue for their own card)
                nxt = o = None
                for x in self.queue:
                    if x.kind != kind:
                        continue
                    o = next((y for y in options_for(x, self.profile) if y.id == oid), None)
                    if o is not None:
                        nxt = x
                        break
                if nxt is None:
                    break
                box.set_count(n, total)
                if not box.tick("Starting"):
                    cancelled = True
                    break
                # an option fitted to each target (a bridge's corners) takes that target's own numbers; the one on
                # the card keeps what the card shows
                mine = params if (not o.fitted or nxt.key == t.key) else o.defaults()
                c = self._candidate(nxt, o, mine, box=box)
                if c.error == "cancelled":
                    cancelled = True
                    break
                box.tick("Re-checking the part")
                if not self._apply_candidate(c, rerun=False):
                    left.append(f"{nxt.title} at {nxt.where}: {c.verdict}")
                    left_targets.append(nxt)
                    self._deal(nxt)
                    self._rebuild_queue()
                    continue
                n += 1
            box.set_count(n, total)
            box.tick("Reapplying the checks")
            self.win.rerun_checks()
        finally:
            box.done_ok()
        if left_targets:
            self._back.append(left_targets)
            self._fwd.clear()
        msg = f"Applied {opt.label} to {n} of {total} finding{'s' if total != 1 else ''}."
        if cancelled:
            msg = f"Cancelled after {n} of {total}; the fixes already applied stay (Undo takes them back one at a time)."
        elif left:
            msg += (f" Left as {'they are' if len(left) > 1 else 'it is'} ({len(left)}, Back returns to "
                    f"{'them' if len(left) > 1 else 'it'}): " + " | ".join(left))
        self.win.statusBar().showMessage(msg)
        self.index = 0
        self._show_current()

    def skip(self) -> None:
        t = self._current()
        if t is None:
            return
        self._deal(t)
        self._back.append([t])
        self._fwd.clear()
        self._refilter()
        self._show_current()

    def skip_all(self) -> None:
        """Skip every remaining finding of the current kind in one press. Nothing is changed on the model, so there
        is no question first, as Apply to all has: Back brings the whole group back."""
        t = self._current()
        if t is None:
            return
        group = [x for x in self.queue if x.kind == t.kind]
        group.sort(key=lambda x: x is not t)           # the one on the card first: Back returns to it
        for x in group:
            self._deal(x)
        self._back.append(group)
        self._fwd.clear()
        self._refilter()
        n = len(group)
        self.win.statusBar().showMessage(
            f"Skipped {n} finding{'s' if n != 1 else ''} ({t.kind}); left as {'they are' if n != 1 else 'it is'}. "
            f"Back brings {'them' if n != 1 else 'it'} back.")
        self.index = 0
        self._show_current()

    def back(self) -> None:
        """Return to what was skipped last: one finding, or the group a Skip all (or an Apply to all that refused
        some) left. They go back in the queue where they belong and the card shows the first of them."""
        if not self._back:
            return
        group = self._back.pop()
        for x in group:
            self._undeal(x)
        self._fwd.append(group)
        self._refilter()
        at = self._index_of(group[0])
        if at is not None:
            self.index = at
        n = len(group)
        self.win.statusBar().showMessage(
            f"Back: {group[0].title} at {group[0].where}" + (f" and {n - 1} more of its kind" if n > 1 else "")
            + ". Forward skips " + ("them" if n > 1 else "it") + " again.")
        self._show_current()

    def forward(self) -> None:
        """Undo the last Back: skip that finding (or group) again."""
        if not self._fwd:
            return
        group = self._fwd.pop()
        for x in group:
            self._deal(x)
        self._back.append(group)
        self._refilter()
        self._show_current()

    def undo_last(self) -> None:
        if not self.undo:
            return
        model, entry, handled = self.undo.pop()
        if self.log and self.log[-1] == entry:
            self.log.pop()
        if handled is not None:
            self.skipped.discard(handled.key)
            self._dealt = [s for s in self._dealt if s is not handled]
        self.win.replace_model(model)
        self._rebuild_queue()
        self.win.statusBar().showMessage(f"Undone: {entry}")
        self._show_current()

    def finish(self) -> None:
        """Finish: export the fixed solid as STEP, or just go back to the view with the fixes kept (Paul,
        24/10/2026). The Export STEP button on the viewport writes the same solid at any later time."""
        if not self.log:
            QMessageBox.information(self.win, APP_NAME, "Nothing has been applied yet, so there is nothing to write.")
            return
        n = len(self.log)
        box = QMessageBox(self.win)
        box.setWindowTitle(f"{APP_NAME}: finish Scan and Fix")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"{n} fix{'es' if n != 1 else ''} applied.")
        box.setInformativeText("Export the fixed model as a STEP file now, or go back to the view and keep working "
                               "with the fixes in place? Export STEP on the viewport writes the model at any time.")
        btn_export = box.addButton("Export STEP...", QMessageBox.ButtonRole.AcceptRole)
        btn_view = box.addButton("Back to the view", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(btn_export)
        box.exec()
        clicked = box.clickedButton()
        if clicked is btn_view:
            self.stop()
            return
        if clicked is not btn_export:
            return
        path = self.win.export_step()
        if path is None:
            return
        self._summary(path)
        self.stop()

    def _summary(self, path: Path) -> None:
        text = "\n".join(f"{i + 1}. {line}" for i, line in enumerate(self.log))
        dlg = QDialog(self.win)
        dlg.setWindowTitle(f"{APP_NAME}: what changed")
        lay = QVBoxLayout(dlg)
        from layerwise.model.step_loader import count_solids
        bodies = count_solids(self.win.model.shape) - 1 if self.win.model is not None and self.win.model.shape is not None else 0
        what = ("The file is a plain solid with these edits cut in." if bodies < 1 else
                f"The file holds the part with these edits cut in, and {bodies} support "
                f"{'body' if bodies == 1 else 'bodies'} beside it: keep them with the part when you slice.")
        intro = QLabel(f"Written to {path}\n\n{what} To keep your CAD model the master, make the same changes there:")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        box = QPlainTextEdit(text)
        box.setReadOnly(True)
        box.setMinimumSize(560, 200)
        lay.addWidget(box)
        row = QHBoxLayout()
        row.addStretch(1)
        copy = QPushButton("Copy")
        copy.setObjectName("Secondary")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(text))
        close = QPushButton("Close")
        close.clicked.connect(dlg.accept)
        row.addWidget(copy)
        row.addWidget(close)
        lay.addLayout(row)
        dlg.exec()
