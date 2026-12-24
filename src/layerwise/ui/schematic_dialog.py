"""Create Schematics PDF: the picker (phase 4 of the schematics plan, 18/12/2026).

Paul: "when you run the report you could bring up cards that the user can pick from.. maybe give the option of 4
for each orientation.. it could be like simple, standard and complex". The sheet as it will be written is on the
left, drawn by the code that writes the PDF. On the right each of the three line views has three cards, the same
view dimensioned to three depths (Basic, Standard, Complete: his names of 19/12/2026, in place of the four of
0.7.0); it opens on the ones the software would pick. Above them are the drawing standard (ISO / BS 8888 or
ASME: how the callouts are written, first or third angle, and the projection symbol) and the corner everything
is measured from, on one line; under them a colour for the lines, the text and the part (all his asks of
23/12/2026). Nothing
is written until Save PDF.

The choice is remembered when it is the user's own (QSettings schematic/levels, schematic/datum): someone who
always wants Complete sets it once. Left on the suggested cards, the next part gets its own suggestion. The
standard and the two colours are always remembered (schematic.Look).
"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QColorDialog, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from layerwise import brand, dimensions, schematic
from layerwise.drawing import Drawing
from layerwise.model import LoadedModel

CARD = QSize(120, 88)                                # a card's picture, px (the shape of its 150 x 110 mm paper)
VIEW_TITLES = {"top": "TOP VIEW", "front": "FRONT VIEW", "right": "RIGHT VIEW"}
# the colours offered for the lines and for the text: name -> #RRGGBB, None being the sheet's own
SWATCHES = {"line": (("Default", None), ("Black", "#111111"), ("Grey", "#4A4F57"), ("Blue", "#1F5FBF"), ("Red", "#C0392B"),
                     ("Green", "#1E7B4B")),
            "text": (("Default", None), ("Black", "#111111"), ("Navy", "#16224A"), ("Blue", "#1F5FBF"), ("Red", "#C0392B"),
                     ("Green", "#1E7B4B")),
            "part": (("Default", None), ("Navy", "#2F4A8A"), ("Blue", "#3D8BD9"), ("Red", "#D4543F"), ("Green", "#3FA66B"),
                     ("Orange", "#E8912D"))}
SWATCH_DEFAULT = {"line": schematic.INK, "text": schematic.DIM, "part": "#B9BDC4"}     # what the Default swatch is painted with
COLOUR_TITLES = {"line": "Line colour", "text": "Text colour", "part": "Part colour"}


def _square(colour: str) -> QIcon:
    """A swatch's face: a plain square of the colour."""
    pix = QPixmap(32, 32)
    pix.fill(QColor(colour))
    return QIcon(pix)


class _Preview(QLabel):
    """The sheet, redrawn to fit whenever the dialog is resized."""

    def __init__(self, redraw) -> None:
        super().__init__()
        self._redraw = redraw
        self.setMinimumSize(560, 396)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(60)
        self._timer.timeout.connect(redraw)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._timer.start()


class SchematicDialog(QDialog):
    def __init__(self, model: LoadedModel, lines: Drawing, profile, results: dict, rules: list, pictures: dict[str, bytes],
                 settings: QSettings | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Create Schematics PDF")
        self.setModal(True)
        self.model, self.lines, self.profile, self.results, self.rules, self.pictures = model, lines, profile, results, rules, pictures
        self.settings = settings
        self.path: Path | None = None
        self.preview_image = None
        saved = settings.value("schematic/datum", "bl") if settings is not None else "bl"
        self.datum = saved if saved in dimensions.DATUMS else "bl"
        self.look = schematic.Look.load(settings)
        self.suggested = dimensions.suggest(model, lines, self.datum)
        self.levels = dict(self.suggested)
        if settings is not None:
            try:
                mine = json.loads(settings.value("schematic/levels", "") or "{}")
            except ValueError:
                mine = {}
            mine = {k: dimensions.OLD_NAMES.get(v, v) for k, v in mine.items() if isinstance(v, str)}
            self.levels.update({k: v for k, v in mine.items() if k in dimensions.VIEW_KEYS and v in dimensions.LEVELS})

        root = QHBoxLayout(self)
        root.setSpacing(16)
        self.preview = _Preview(self._draw_preview)
        root.addWidget(self.preview, 1)

        right = QVBoxLayout()                            # the cards scroll on a small screen; the two buttons stay put
        root.addLayout(right, 0)
        holder = QWidget()
        side = QVBoxLayout(holder)
        side.setContentsMargins(0, 0, 8, 0)
        side.setSpacing(8)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(holder)
        right.addWidget(scroll, 1)
        self._scroll, self._holder = scroll, holder
        head = QLabel("Please select the level of detail you require in your schematic drawings below.")    # Paul's words, 19/12
        head.setObjectName("Heading")
        head.setWordWrap(True)
        side.addWidget(head)
        self.lbl_score = QLabel()
        side.addWidget(self.lbl_score)
        self.lbl_beyond = QLabel()
        self.lbl_beyond.setObjectName("Sub")
        self.lbl_beyond.setWordWrap(True)
        side.addWidget(self.lbl_beyond)

        # the "Set every view to" row of buttons came off at Paul's word (23/12); set_all() stays for the tests
        row = QHBoxLayout()
        row.addWidget(QLabel("Drawing standard"))
        self.cmb_standard = QComboBox()
        for code, name in dimensions.STANDARDS.items():
            self.cmb_standard.addItem(name, code)
        self.cmb_standard.setToolTip("ISO / BS 8888: first angle projection, a hole with no depth given goes through.\n"
                                     "ASME Y14.5: third angle projection, through holes marked THRU.")
        self.cmb_standard.setCurrentIndex(list(dimensions.STANDARDS).index(self.look.standard))
        self.cmb_standard.currentIndexChanged.connect(lambda _i: self.set_standard(self.cmb_standard.currentData()))
        row.addWidget(self.cmb_standard)
        row.addSpacing(14)                           # the two on one line (Paul, 23/12)
        row.addWidget(QLabel("Measured from the"))
        self.cmb_datum = QComboBox()
        for code, name in dimensions.DATUMS.items():
            self.cmb_datum.addItem(name.lower() + " corner", code)
        self.cmb_datum.setCurrentIndex(list(dimensions.DATUMS).index(self.datum))
        self.cmb_datum.currentIndexChanged.connect(lambda _i: self.set_datum(self.cmb_datum.currentData()))
        row.addWidget(self.cmb_datum)
        row.addStretch(1)
        side.addLayout(row)

        self.cards: dict[str, dict[str, QToolButton]] = {}
        self._groups: list[QButtonGroup] = []
        for view in dimensions.VIEW_KEYS:
            head = QLabel(VIEW_TITLES[view])
            head.setObjectName("Heading")
            side.addWidget(head)
            grid = QGridLayout()
            grid.setSpacing(6)
            group = QButtonGroup(self)
            group.setExclusive(True)
            self._groups.append(group)
            self.cards[view] = {}
            for col, level in enumerate(dimensions.LEVELS):
                b = QToolButton()
                b.setObjectName("SchematicCard")
                b.setCheckable(True)
                b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
                b.setIconSize(CARD)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _c=False, v=view, lv=level: self.set_level(v, lv))
                group.addButton(b)
                grid.addWidget(b, 0, col)
                self.cards[view][level] = b
            side.addLayout(grid)

        head = QLabel("COLOURS")
        head.setObjectName("Heading")
        side.addWidget(head)
        self.swatches: dict[str, dict[str | None, QToolButton]] = {}
        self.btn_custom: dict[str, QPushButton] = {}
        for which in SWATCHES:
            row = QHBoxLayout()
            row.setSpacing(6)
            name = QLabel(COLOUR_TITLES[which])
            name.setMinimumWidth(78)
            row.addWidget(name)
            self.swatches[which] = {}
            for title, value in SWATCHES[which]:
                b = QToolButton()
                b.setObjectName("SchematicSwatch")
                b.setCheckable(True)
                b.setFixedSize(26, 26)
                b.setToolTip(title)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setIcon(_square(value or SWATCH_DEFAULT[which]))
                b.setIconSize(QSize(16, 16))
                b.clicked.connect(lambda _c=False, w=which, v=value: self.set_colour(w, v))
                row.addWidget(b)
                self.swatches[which][value] = b
            custom = QPushButton("Custom...")
            custom.setAutoDefault(False)
            custom.setToolTip(f"Pick any {COLOUR_TITLES[which].lower()}.")
            custom.clicked.connect(lambda _c=False, w=which: self._pick_colour(w))
            row.addWidget(custom)
            self.btn_custom[which] = custom
            row.addStretch(1)
            side.addLayout(row)
        side.addStretch(1)

        row = QHBoxLayout()
        row.addStretch(1)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setAutoDefault(False)
        self.btn_cancel.clicked.connect(self.reject)
        row.addWidget(self.btn_cancel)
        self.btn_save = QPushButton("Save PDF...")
        self.btn_save.setObjectName("Primary")
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self._save)
        row.addWidget(self.btn_save)
        right.addLayout(row)

        self.setStyleSheet(
            "QToolButton#SchematicCard { border: 1px solid %s; border-radius: 6px; padding: 5px; background: transparent; }"
            "QToolButton#SchematicCard:hover { border-color: %s; }"
            "QToolButton#SchematicCard:checked { border: 2px solid %s; padding: 4px; }"
            "QToolButton#SchematicSwatch { border: 1px solid %s; border-radius: 5px; background: transparent; }"
            "QToolButton#SchematicSwatch:hover { border-color: %s; }"
            "QToolButton#SchematicSwatch:checked { border: 2px solid %s; }"
            % (brand.TRACK, brand.SKY, brand.SKY, brand.TRACK, brand.SKY, brand.SKY))
        self._draw_cards()
        self._refresh()
        scroll.setMinimumWidth(holder.sizeHint().width() + 24)
        screen = (parent.screen() if parent is not None else self.screen()).availableGeometry()
        self.resize(min(1440, screen.width() - 40), min(max(860, holder.sizeHint().height() + 90), screen.height() - 60))

    # ---- what the user can set -----------------------------------------------------------------
    def set_level(self, view: str, level: str) -> None:
        if view in self.levels and level in dimensions.LEVELS:
            self.levels[view] = level
            self._refresh()

    def set_all(self, level: str) -> None:
        """Every view to one level, or ("suggested") each back to the card the software would pick."""
        if level == "suggested":
            self.levels = dict(self.suggested)
        elif level in dimensions.LEVELS:
            self.levels = {v: level for v in dimensions.VIEW_KEYS}
        self._refresh()

    def set_datum(self, code: str) -> None:
        if code in dimensions.DATUMS and code != self.datum:
            self.datum = code
            self.suggested = dimensions.suggest(self.model, self.lines, code)
            self._draw_cards()
            self._refresh()

    def set_standard(self, code: str) -> None:
        if code in dimensions.STANDARDS and code != self.look.standard:
            self.look = replace(self.look, standard=code)
            self.cmb_standard.setCurrentIndex(list(dimensions.STANDARDS).index(code))
            self._draw_cards()
            self._refresh()

    def set_colour(self, which: str, value: str | None) -> None:
        """The colour of the lines (\"line\"), the text (\"text\") or the part in its pictures (\"part\"): #RRGGBB, or None
        for the sheet's own."""
        if which not in SWATCHES:
            return
        self.look = replace(self.look, **{which: schematic.colour(value)})
        if which != "part":                              # the cards are line views: the part's colour is not in them
            self._draw_cards()
        self._refresh()

    def _pick_colour(self, which: str) -> None:
        now = getattr(self.look, which) or SWATCH_DEFAULT[which]
        chosen = QColorDialog.getColor(QColor(now), self, COLOUR_TITLES[which])
        if chosen.isValid():
            self.set_colour(which, chosen.name())

    def dims(self) -> dict:
        return dimensions.plan(self.model, self.lines, self.levels, self.datum, self.look.standard)

    # ---- drawing ------------------------------------------------------------------------------
    def _draw_cards(self) -> None:
        """The nine cards' pictures and captions, for the datum, the standard and the colours as they stand."""
        feats = dimensions.features(self.model)
        assigned = dimensions.assign(feats, self.lines)
        ratio = self.devicePixelRatioF()
        for view, by_level in self.cards.items():
            for level, b in by_level.items():
                d = dimensions.restyle(dimensions.plan_view(feats, self.lines, view, level, self.datum, assigned), self.look.standard)
                img = schematic.view_image(int(CARD.width() * ratio), int(CARD.height() * ratio), self.lines.views[view], d,
                                           look=self.look)
                pix = QPixmap.fromImage(img)
                pix.setDevicePixelRatio(ratio)
                b.setIcon(QIcon(pix))
                # no "suggested" under the one the software would pick (Paul, 23/12): the picker opens on it
                b.setText(f"{dimensions.NAMES[level]}\n{d.count} dimension{'s' if d.count != 1 else ''}")
                b.setToolTip({"basic": "The overall sizes, and the size of every hole, boss and slot facing this view.",
                              "standard": "Adds where each of those sits, and the main steps you can see in this view.",
                              "complete": "Adds every step, the radii and the angles, and draws the hidden edges."}[level])

    def _refresh(self) -> None:
        for view, by_level in self.cards.items():
            for level, b in by_level.items():
                b.setChecked(self.levels[view] == level)
        for which, by_value in self.swatches.items():
            now = getattr(self.look, which)
            for value, b in by_value.items():
                b.setChecked(value == now)
            own = now is not None and now not in by_value         # a colour of the user's own shows on its button
            self.btn_custom[which].setIcon(_square(now) if own else QIcon())
        sheet = self.dims()
        _done, total = dimensions.defined(self.model, sheet)
        # the count of faces pinned down came off the picker at Paul's word (19/12); only a mesh still gets a line here
        self.lbl_score.setText("" if total else "Read from a mesh: holes and levels are fitted to its facets, to 0.1 mm.")
        self.lbl_score.setVisible(not total)
        beyond = dimensions.features(self.model).beyond
        said = [f"{beyond} curved or freeform face{'s' if beyond != 1 else ''} cannot be dimensioned yet."] if beyond else []
        tabled = [v for v in dimensions.VIEW_KEYS if sheet[v].table]
        if tabled:
            said.append(f"Too many holes to label in the {' and '.join(tabled)} view: each is tagged, and a table on page 2 "
                        "gives where it is.")
        crowded = [v for v in dimensions.VIEW_KEYS if sheet[v].left_out]
        if crowded:
            n = sum(sheet[v].left_out for v in crowded)
            said.append(f"{n} lesser dimension{'s' if n != 1 else ''} would not fit in the {' and '.join(crowded)} view and "
                        f"{'were' if n != 1 else 'was'} left out.")
        self.lbl_beyond.setText(" ".join(said))
        self.lbl_beyond.setVisible(bool(said) or bool(crowded))
        self._draw_preview()

    def _draw_preview(self) -> None:
        ratio = self.devicePixelRatioF()
        w = max(self.preview.width() - 2, 200)
        h = max(self.preview.height() - 2, 140)
        width = int(min(w, h * schematic.SHEET_W / schematic.SHEET_H) * ratio)
        img = schematic.sheet_image(width, self.model, self.profile, self.results, self.rules, self.pictures, self.lines,
                                    self.dims(), self.datum, self.look)
        self.preview_image = img
        pix = QPixmap.fromImage(img)
        pix.setDevicePixelRatio(ratio)
        self.preview.setPixmap(pix)

    # ---- leaving ------------------------------------------------------------------------------
    def _save(self) -> None:
        chosen, _ = QFileDialog.getSaveFileName(self, "Create Schematics PDF", str(schematic.default_path(self.model)), "PDF (*.pdf)")
        if chosen:
            self.path = Path(chosen)
            self.accept()

    def accept(self) -> None:
        if self.settings is not None:
            self.settings.setValue("schematic/datum", self.datum)
            self.look.save(self.settings)
            own = {v: lv for v, lv in self.levels.items() if lv != self.suggested[v]}
            self.settings.setValue("schematic/levels", json.dumps(own))      # only what differs from the suggestion
        super().accept()
