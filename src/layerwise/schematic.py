"""The schematics PDF: a one-page A4 landscape drawing sheet of the part as it sits (Paul, 09/12/2026).

Third-angle layout: TOP above FRONT on the left, RIGHT beside FRONT, ISOMETRIC top right. The three orthographic
views share one paper scale (stated in the title block). A STEP part is drawn as lines (drawing.py): the kernel's
visible edges thick, the seams of fillets thin, a centre line on every hole, boss and slot, and its hidden edges
dashed when the view's level asks for them. Its dimensions are worked out by dimensions.py at the level chosen for
each view and placed by dimlayout.py; the room they need sets the scale, which is taken down to the next ordinary
drawing scale (1:1, 1:1.5, 1:2 ...). A mesh has no solid to project, so its three views are still pictures with
the overall sizes, measured off the part's silhouette in each capture; the isometric is a picture for both.
The title block names the part, the date and the printer profile; the notes box lists each check's verdict.

Everything is drawn with QPainter in millimetres through `_Sheet`, onto a QPdfWriter for the file and onto a
QImage for the picker's preview and its cards, so what is chosen is what is written. The painter itself is NOT
scaled, because text drawn through a scaled painter is hinted at its tiny nominal size first (the full stops
vanished).
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from layerwise import APP_NAME, __version__, brand, dimlayout
from layerwise.dimensions import DATUMS, STANDARDS, ViewDims, defined, num
from layerwise.drawing import Drawing, View
from layerwise.model import LoadedModel
from layerwise.report import SEVERITY_LABEL
from layerwise.rules import PrinterProfile, Rule, RuleResult, Severity

SHEET_W, SHEET_H = 297.0, 210.0                        # A4 landscape, mm
MARGIN = 8.0
STRIP_H = 26.0                                         # title block + notes along the bottom
TITLE_W = 112.0
PAD, LABEL_ROOM, DIM_ROOM = 5.0, 7.0, 13.0             # inside a cell: its edge, the view's name, a picture's two sizes
VIEW_ORDER = ("top", "front", "right", "iso")
# view key -> (horizontal dimension axis, vertical dimension axis), as indices into model.size (the picture views)
DIMS = {"top": (0, 1), "front": (0, 2), "right": (1, 2)}
LABELS = {"top": "TOP", "front": "FRONT", "right": "RIGHT", "iso": "ISOMETRIC"}
# the line views: colour, and width in mm of paper (thick for the outline, thin for the rest, as on any drawing)
INK, HIDDEN, SMOOTH, CENTRE, DIM = "#16224A", "#7D879B", "#A7AEBB", "#4A4F57", "#4A4F57"
W_VISIBLE, W_HIDDEN, W_THIN, W_DIM = 0.35, 0.18, 0.13, 0.18
DASHES = (2.0, 1.0)                                     # hidden edges: mm of dash, mm of gap
CHAIN = (4.0, 0.8, 0.8, 0.8)                            # centre lines: long dash, gap, short dash, gap
CENTRE_OVER = 2.0                                       # mm of paper a centre line runs past its feature
# the ordinary drawing scales (paper mm per model mm), largest first
SCALES = (10.0, 5.0, 4.0, 3.0, 2.5, 2.0, 1.5, 1.0, 1 / 1.5, 0.5, 0.4, 1 / 3, 0.25, 0.2, 1 / 6, 0.125, 0.1, 1 / 12,
          1 / 15, 0.05, 0.04, 1 / 30, 0.025, 0.02, 1 / 75, 0.01)


@dataclass(frozen=True)
class Look:
    """How the sheet is drawn, as chosen in the picker (Paul, 23/12/2026): the drawing standard, and a colour for
    the lines and for the text. `standard` "iso" lays the views out in first angle, "asme" in third, each with its
    projection symbol in the title block; dimensions.styled writes the callouts to match. A colour left as None
    keeps the sheet's own two tones. `line` colours the part's edges and the frame; `text` colours every word and
    figure, and the dimension lines and arrows that belong to them; `part` colours the part in its pictures (the
    isometric, and all four views of a part that could only be pictured), which are grey as they are taken."""
    standard: str = "iso"
    line: str | None = None
    text: str | None = None
    part: str | None = None

    @property
    def first(self) -> bool:
        return self.standard != "asme"

    @staticmethod
    def load(settings) -> "Look":
        """The look last saved (QSettings schematic/standard, line_colour, text_colour), or the defaults."""
        if settings is None:
            return Look()
        standard = str(settings.value("schematic/standard", "iso") or "iso")
        return Look(standard if standard in STANDARDS else "iso", colour(settings.value("schematic/line_colour", "")),
                    colour(settings.value("schematic/text_colour", "")), colour(settings.value("schematic/part_colour", "")))

    def save(self, settings) -> None:
        if settings is not None:
            settings.setValue("schematic/standard", self.standard)
            settings.setValue("schematic/line_colour", self.line or "")
            settings.setValue("schematic/text_colour", self.text or "")
            settings.setValue("schematic/part_colour", self.part or "")


def colour(value) -> str | None:
    """A colour as #RRGGBB, or None for anything that is not one."""
    s = str(value or "").strip()
    return s.upper() if re.fullmatch(r"#[0-9a-fA-F]{6}", s) else None


def tint(hex_colour: str, white: float) -> str:
    """The colour mixed with this share of white: the hidden edges and fillet seams of a coloured drawing."""
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(c + (255 - c) * white):02X}" for c in (r, g, b))


def default_path(model: LoadedModel) -> Path:
    return model.path.with_name(model.path.stem + "_schematic.pdf")


def silhouette(png: bytes) -> tuple[np.ndarray, tuple[int, int, int, int] | None]:
    """The image as an (h, w, 3) array and the pixel box (x0, y0, x1, y1) of everything that is not background,
    taking the background from the top-left pixel (the capture is on flat white)."""
    from PIL import Image
    img = np.ascontiguousarray(np.asarray(Image.open(io.BytesIO(png)).convert("RGB")))
    bg = img[0, 0].astype(int)
    mask = np.abs(img.astype(int) - bg).sum(axis=2) > 24
    rows = np.where(mask.any(axis=1))[0]
    cols = np.where(mask.any(axis=0))[0]
    if not len(rows) or not len(cols):
        return img, None
    return img, (int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1)


def tinted(img: np.ndarray, hex_colour: str) -> np.ndarray:
    """A grey picture of the part on white, with the part in this colour. Its brightest face takes the colour
    itself and the darker ones a darker shade of it, so the shading that gives the picture its depth is kept;
    anything lighter than that face (the smoothed edge against the paper) runs on up to white, so the paper stays
    white and no fringe is left round the part."""
    rgb = np.array([int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)], dtype=float) / 255.0
    g = img.astype(float).mean(axis=2) / 255.0
    body = g[g < 0.97]
    if not body.size:
        return img
    ref = min(float(np.percentile(body, 95)), 0.96)
    shade = np.clip(g / ref, 0.0, 1.0)[..., None]                    # 1 on the brightest face, less in the shade
    lift = np.clip((g - ref) / (1.0 - ref), 0.0, 1.0)[..., None]     # 0 on the part, 1 on the paper
    out = rgb * shade * (1.0 - lift) + lift
    return np.ascontiguousarray((out * 255.0 + 0.5).astype(np.uint8))


def nice_scale(limit: float) -> float:
    """The largest ordinary drawing scale that is no bigger than `limit`."""
    for s in SCALES:
        if s <= limit + 1e-9:
            return s
    return limit


def scale_text(scale: float) -> str:
    return f"SCALE {num(scale)}:1" if scale >= 1.0 else f"SCALE 1:{num(1.0 / scale)}"


class _Sheet:
    """A QPainter addressed in millimetres: `k` is the device's pixels per mm."""

    def __init__(self, painter, k: float, look: Look | None = None) -> None:
        from PySide6.QtGui import QPainter
        self.p, self.k, self.look = painter, k, look or Look()
        for hint in (QPainter.RenderHint.Antialiasing, QPainter.RenderHint.SmoothPixmapTransform,
                     QPainter.RenderHint.TextAntialiasing):
            painter.setRenderHint(hint, True)
        self._widths: dict[str, float] = {}

    def pt(self, x: float, y: float):
        from PySide6.QtCore import QPointF
        return QPointF(x * self.k, y * self.k)

    def rect(self, x: float, y: float, w: float, h: float):
        from PySide6.QtCore import QRectF
        return QRectF(x * self.k, y * self.k, w * self.k, h * self.k)

    def pen(self, colour, width_mm: float):
        from PySide6.QtGui import QPen
        return QPen(colour, width_mm * self.k)

    def font(self, height_mm: float, bold: bool = False):
        from PySide6.QtGui import QFont
        f = QFont("Segoe UI")
        f.setPixelSize(max(int(round(height_mm * self.k)), 4))
        f.setBold(bold)
        return f

    def line(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.p.drawLine(self.pt(x0, y0), self.pt(x1, y1))

    def text(self, x: float, y: float, w: float, h: float, flags, s: str) -> None:
        self.p.drawText(self.rect(x, y, w, h), flags, s)

    def measure(self, s: str) -> float:
        """The width in mm of a dimension figure or note at the height dimlayout places them."""
        if s not in self._widths:
            from PySide6.QtGui import QFontMetricsF
            self._widths[s] = QFontMetricsF(self.font(dimlayout.TH)).horizontalAdvance(s) / self.k
        return self._widths[s]


def _cells(tx: float = 0.5, ty: float = 0.5, first: bool = False) -> tuple[dict[str, tuple[float, float, float, float]], tuple[float, ...]]:
    """The four cells, the left column taking `tx` of the width and the top row `ty` of the height. Third angle:
    TOP over FRONT on the left, RIGHT beside FRONT. First angle is the same sheet turned about: FRONT top right,
    TOP under it and RIGHT on its left, so each view sits on the far side of FRONT from where it is seen."""
    fx0, fy0, fx1, fy1 = MARGIN, MARGIN, SHEET_W - MARGIN, SHEET_H - MARGIN
    strip_y = fy1 - STRIP_H
    mid_x = fx0 + (fx1 - fx0) * tx
    mid_y = fy0 + (strip_y - fy0) * ty
    quarter = {"tl": (fx0, fy0, mid_x - fx0, mid_y - fy0), "bl": (fx0, mid_y, mid_x - fx0, strip_y - mid_y),
               "br": (mid_x, mid_y, fx1 - mid_x, strip_y - mid_y), "tr": (mid_x, fy0, fx1 - mid_x, mid_y - fy0)}
    where = ({"right": "tl", "front": "tr", "top": "br", "iso": "bl"} if first else
             {"top": "tl", "front": "bl", "right": "br", "iso": "tr"})
    cells = {v: quarter[q] for v, q in where.items()}  # (x, y, w, h) in mm
    return cells, (fx0, fy0, fx1, fy1, strip_y, mid_x, mid_y)


def _avail(cell, dims: bool = False) -> tuple[float, float, float, float]:
    x, y, w, h = cell
    x, y, w, h = x + PAD, y + PAD + LABEL_ROOM, w - 2 * PAD, h - 2 * PAD - LABEL_ROOM
    return (x, y, w - DIM_ROOM, h - DIM_ROOM) if dims else (x, y, w, h)


def arrange(drawing: Drawing, dims: dict[str, ViewDims], measure, first: bool = False) -> tuple[float, dict[str, tuple], tuple[float, float]]:
    """The sheet's scale, for each line view (left, top, placed): where its box goes and its dimensions' marks, and
    how the sheet is split between the cells, (tx, ty) for _cells. The scale is the largest ordinary one at which
    every view fits its cell with its dimensions round it. The cells are not four equal quarters: a flat part's
    TOP view is deep and its FRONT view shallow, so the paper is shared in proportion to what each row and column
    needs, within limits that leave the isometric a fair cell. TOP and FRONT keep one left edge and FRONT and RIGHT
    one top edge, so the views stay in line. Inside, `cx` is the share of the width given to the column TOP and
    FRONT stand in and `cy` the share of the height given to TOP's row; in first angle those are the right column
    and the bottom row, so the split handed back is turned about."""
    vw = {v: drawing.views[v] for v in DIMS}
    cells0, (fx0, fy0, fx1, _fy1, strip_y, _mx, _my) = _cells()
    total_w, total_h = fx1 - fx0, strip_y - fy0
    fixed_w, fixed_h = 2 * PAD, 2 * PAD + LABEL_ROOM           # what a cell spends on its edge and its view's name
    lo, hi = 0.32, 0.68                                        # how unequal the split may get
    scale = nice_scale(min((total_h * hi - fixed_h) / max(vw["top"].height, 1e-6), (total_h * hi - fixed_h) / max(vw["front"].height, 1e-6),
                           (total_w * hi - fixed_w) / max(vw["top"].width, 1e-6), (total_w * hi - fixed_w) / max(vw["right"].width, 1e-6),
                           (total_h - 2 * fixed_h) / max(vw["top"].height + vw["front"].height, 1e-6),
                           (total_w - 2 * fixed_w) / max(vw["top"].width + vw["right"].width, 1e-6)))
    placed, m, cx, cy = {}, {}, 0.5, 0.5
    steps = [s for s in SCALES if s <= scale + 1e-9] or [scale]
    for n, scale in enumerate(steps):
        for _settle in range(2):                               # the split moves the room a note has, and so the notes
            room = {v: (total_w * (cx if v != "right" else 1.0 - cx)) - fixed_w - vw[v].width * scale - 2.0 for v in DIMS}
            placed = {v: dimlayout.place(vw[v], dims[v], scale, measure, room[v], room[v]) for v in DIMS}
            m = {"col_l": max(placed["top"].left, placed["front"].left), "col_r": max(placed["top"].right, placed["front"].right),
                 "row_t": max(placed["front"].top, placed["right"].top), "row_b": max(placed["front"].bottom, placed["right"].bottom)}
            need_top = vw["top"].height * scale + placed["top"].top + placed["top"].bottom + fixed_h
            need_row = vw["front"].height * scale + m["row_t"] + m["row_b"] + fixed_h
            need_col = vw["top"].width * scale + m["col_l"] + m["col_r"] + fixed_w
            need_right = vw["right"].width * scale + placed["right"].left + placed["right"].right + fixed_w
            cy = min(hi, max(lo, need_top / (need_top + need_row)))
            cx = min(hi, max(lo, need_col / (need_col + need_right)))
        if (need_top <= total_h * cy + 1e-6 and need_row <= total_h * (1.0 - cy) + 1e-6
                and need_col <= total_w * cx + 1e-6 and need_right <= total_w * (1.0 - cx) + 1e-6) or n == len(steps) - 1:
            break
    tx, ty = (1.0 - cx, 1.0 - cy) if first else (cx, cy)
    cells = _cells(tx, ty, first)[0]
    av = {v: _avail(cells[v]) for v in DIMS}
    out = {}
    for v in DIMS:
        ax, ay, aw, ah = av[v]
        w, h = vw[v].width * scale, vw[v].height * scale
        ml, mr = (m["col_l"], m["col_r"]) if v != "right" else (placed[v].left, placed[v].right)
        mt, mb = (m["row_t"], m["row_b"]) if v != "top" else (placed[v].top, placed[v].bottom)
        out[v] = (ax + ml + max(0.0, aw - ml - mr - w) / 2, ay + mt + max(0.0, ah - mt - mb - h) / 2, placed[v])
    return scale, out, (tx, ty)


def paint_sheet(sh: _Sheet, model: LoadedModel, profile: PrinterProfile, results: dict[str, RuleResult], rules: list[Rule],
                views: dict[str, bytes], drawing: Drawing | None = None, dims: dict[str, ViewDims] | None = None,
                datum: str = "bl") -> dict:
    """Draw the whole sheet as `sh.look` has it. Returns what was decided on the way: the scale, and each line
    view's placement."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage
    p = sh.p
    look = sh.look
    edge = QColor(look.line or brand.NAVY)             # the frame and the cells' dividers go with the lines
    navy, grey, light = QColor(look.text or brand.NAVY), QColor(look.text or "#4A4F57"), QColor("#9AA0A8")
    thin, frame_pen, dim_pen = sh.pen(edge, 0.25), sh.pen(edge, 0.6), sh.pen(grey, 0.2)
    AL = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    AR = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    lined = drawing is not None and dims is not None
    laid: dict[str, tuple] = {}
    scale, split = None, (0.5, 0.5)
    if lined:
        scale, laid, split = arrange(drawing, dims, sh.measure, look.first)
    cells, (fx0, fy0, fx1, fy1, strip_y, mid_x, mid_y) = _cells(*split, look.first)

    # ---- frame, the strip along the bottom, the four cells
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(frame_pen)
    p.drawRect(sh.rect(fx0, fy0, fx1 - fx0, fy1 - fy0))
    sh.line(fx0, strip_y, fx1, strip_y)
    sh.line(fx1 - TITLE_W, strip_y, fx1 - TITLE_W, fy1)
    p.setPen(thin)
    sh.line(mid_x, fy0, mid_x, strip_y)
    sh.line(fx0, mid_y, fx1, mid_y)

    size = np.asarray(model.size, dtype=float)
    decoded = {v: silhouette(png) for v, png in views.items()}
    if look.part:                                      # the part in the colour chosen for it
        decoded = {v: (tinted(img, look.part), box) for v, (img, box) in decoded.items()}

    def px_per_mm(v: str) -> float:
        ax_h, ax_v = DIMS[v]
        _img, (x0, y0, x1, y1) = decoded[v]
        return max((x1 - x0) / max(size[ax_h], 1e-6), (y1 - y0) / max(size[ax_v], 1e-6))

    # the picture views (a mesh): one paper scale that fits all three in their cells
    for v in DIMS:
        if lined or v not in decoded or decoded[v][1] is None:
            continue
        img = decoded[v][0]
        h, w = img.shape[:2]
        ppm = px_per_mm(v)
        _ax, _ay, aw, ah = _avail(cells[v], True)
        k_v = min(aw * ppm / w, ah * ppm / h)
        scale = k_v if scale is None else min(scale, k_v)
    if scale is None:
        scale = 1.0

    def draw_view(v: str) -> None:
        cx, cy, cw, ch = cells[v]
        p.setPen(navy)
        p.setFont(sh.font(3.2, True))
        sh.text(cx + PAD, cy + PAD, cw - 2 * PAD, 4.0, AL, LABELS[v])
        if lined and v in DIMS:
            left, top, placed = laid[v]
            _line_view(sh, drawing.views[v], left, top, scale, dims[v].hidden)
            _marks(sh, placed, left, top)
            return
        if v not in decoded:
            return
        img, box = decoded[v]
        h, w = img.shape[:2]
        ax, ay, aw, ah = _avail(cells[v], v in DIMS)
        if v in DIMS and box is not None:
            ppm = px_per_mm(v)
            draw_w, draw_h = w * scale / ppm, h * scale / ppm
        else:
            f = min(aw / w, ah / h)
            draw_w, draw_h = w * f, h * f
        left = ax + (aw - draw_w) / 2
        top = ay + (ah - draw_h) / 2
        qimg = QImage(img.tobytes(), w, h, 3 * w, QImage.Format.Format_RGB888)
        p.drawImage(sh.rect(left, top, draw_w, draw_h), qimg)
        if v not in DIMS or box is None:
            return
        ax_h, ax_v = DIMS[v]
        sx0, sx1 = left + box[0] * draw_w / w, left + box[2] * draw_w / w
        sy0, sy1 = top + box[1] * draw_h / h, top + box[3] * draw_h / h
        y_dim = sy1 + 6.0                              # horizontal dimension under the part
        _dim_line(sh, dim_pen, grey, (sx0, y_dim), (sx1, y_dim), f"{size[ax_h]:.1f}", (sy1 + 1.0, y_dim + 1.5), True)
        x_dim = sx1 + 6.0                              # vertical dimension to the right of the part
        _dim_line(sh, dim_pen, grey, (x_dim, sy0), (x_dim, sy1), f"{size[ax_v]:.1f}", (sx1 + 1.0, x_dim + 1.5), False)

    for v in VIEW_ORDER:
        draw_view(v)

    # ---- notes box (left of the strip): each check's verdict in two columns, and what the dimensions cover
    nx0, ny0 = fx0 + 3.0, strip_y + 2.0
    p.setPen(navy)
    p.setFont(sh.font(3.0, True))
    sh.text(nx0, ny0, 40.0, 4.0, AL, "NOTES")
    if lined:
        _done, total = defined(model, dims)
        p.setPen(grey)
        p.setFont(sh.font(2.4))
        said = []                                    # the count of faces pinned down came off at Paul's word (19/12)
        if any(d.table for d in dims.values()):
            said.append("HOLE TABLE ON PAGE 2")
        if not total:
            said.append("SIZES FITTED TO A MESH, TO 0.1 MM")
        said.append(f"MEASURED FROM THE {DATUMS[datum].upper()} CORNER")
        sh.text(nx0 + 30.0, ny0, fx1 - TITLE_W - nx0 - 33.0, 4.0, AR, "   |   ".join(said))
    p.setFont(sh.font(2.5))
    col_w = (fx1 - TITLE_W - fx0 - 6.0) / 2
    line_h = 3.5
    for i, rule in enumerate(rules):
        r = results.get(rule.id)
        col, row = divmod(i, 5)
        x, y = nx0 + col * col_w, ny0 + 5.0 + row * line_h
        if r is None:
            p.setPen(light)
            s = f"{rule.id} {rule.title}: not run"
        else:
            p.setPen(QColor(brand.FAIL) if r.worst == Severity.FAIL else QColor(brand.WARN) if r.worst == Severity.WARN else grey)
            s = f"{rule.id} {rule.title}: {SEVERITY_LABEL[r.worst]}"
        sh.text(x, y, col_w - 2.0, line_h, AL, s)

    # ---- title block (right of the strip)
    tx0, ty0 = fx1 - TITLE_W, strip_y
    p.setPen(thin)
    sh.line(tx0, ty0 + STRIP_H / 2, fx1, ty0 + STRIP_H / 2)
    sh.line(tx0 + TITLE_W * 0.5, ty0 + STRIP_H / 2, tx0 + TITLE_W * 0.5, fy1)
    p.setPen(navy)
    p.setFont(sh.font(4.2, True))
    sh.text(tx0 + 3.0, ty0 + 1.0, TITLE_W - 6.0, STRIP_H / 2 - 1.0, AL, model.name)
    p.setFont(sh.font(2.4))
    p.setPen(grey)
    x, y, z = (float(v) for v in size)
    if lined:
        scale_line = scale_text(scale)
    else:
        inv = 1.0 / scale if scale > 0 else 0.0
        scale_line = f"SCALE 1:{inv:.3g}" if inv >= 1.0 else f"SCALE {scale:.3g}:1"
    sh.text(tx0 + 3.0, ty0 + STRIP_H / 2 + 1.0, TITLE_W * 0.5 - 4.0, STRIP_H / 2 - 2.0, AL,
            f"SIZE {x:.1f} x {y:.1f} x {z:.1f} mm\n{scale_line}   {'FIRST' if look.first else 'THIRD'} ANGLE\nALL DIMENSIONS IN MM")
    _projection_symbol(sh, tx0 + TITLE_W * 0.5 - 15.0, ty0 + STRIP_H * 0.75, look.first, sh.pen(grey, 0.2))
    sh.text(tx0 + TITLE_W * 0.5 + 3.0, ty0 + STRIP_H / 2 + 1.0, TITLE_W * 0.5 - 4.0, STRIP_H / 2 - 2.0, AL,
            f"{datetime.now().strftime('%d/%m/%Y %H:%M')}\n{profile.layer_height_mm:g} mm layers, "
            f"{profile.nozzle_mm:g} mm nozzle\n{APP_NAME} {__version__}  |  CDG 3D TECH")
    return {"scale": scale, "laid": laid}


def build_schematic(path: str | Path, model: LoadedModel, profile: PrinterProfile, results: dict[str, RuleResult],
                    rules: list[Rule], views: dict[str, bytes], drawing: Drawing | None = None,
                    dims: dict[str, ViewDims] | None = None, datum: str = "bl", look: Look | None = None) -> Path:
    """Write the sheet as a PDF. `views` holds the captured pictures (PNG bytes by view key). With `drawing` and
    `dims` (a STEP part) the top, front and right views are drawn from its lines with those dimensions and only
    the isometric picture is used; with `drawing` alone they carry the overall sizes."""
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
    path = Path(path)
    if drawing is not None and dims is None:
        from layerwise import dimensions
        dims = dimensions.plan(model, drawing, {}, datum, (look or Look()).standard)
    writer = QPdfWriter(str(path))
    writer.setTitle(f"{model.name} schematic")
    writer.setCreator(f"{APP_NAME} {__version__}")
    writer.setResolution(300)
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Landscape,
                                     QMarginsF(0, 0, 0, 0)))
    painter = QPainter(writer)
    try:
        sh = _Sheet(painter, writer.resolution() / 25.4, look)
        paint_sheet(sh, model, profile, results, rules, views, drawing, dims, datum)
        rows = [(LABELS[v], tag, round(x, dims[v].decimals), round(y, dims[v].decimals), what)
                for v in DIMS for tag, x, y, what in (dims[v].table if dims is not None else [])]
        if rows:
            corners = []
            for v in DIMS:                                 # each view's own zero, in words (a top view's is at the front)
                if dims[v].table:
                    box = drawing.views[v].box
                    corners.append(f"{LABELS[v]} VIEW FROM ITS {'BOTTOM' if abs(dims[v].zero[1] - box[2]) < 1e-6 else 'TOP'} "
                                   f"{'LEFT' if abs(dims[v].zero[0] - box[0]) < 1e-6 else 'RIGHT'} CORNER")
            _table_pages(sh, writer, model, rows, ", ".join(corners))
    finally:
        painter.end()
    return path


def _table_pages(sh: _Sheet, writer, model: LoadedModel, rows: list[tuple], corners: str) -> None:
    """The hole table: a view with more hole positions than can be labelled along it tags each hole (A1, A2 ...)
    and lists its place here. Each row is (view, tag, X, Y, what it is); X and Y are measured from that view's
    own zero, which `corners` names in words."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor
    p = sh.p
    navy, grey = QColor(sh.look.text or brand.NAVY), QColor(sh.look.text or "#4A4F57")
    AL = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    AR = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    row_h, col_w, top = 4.2, 92.0, MARGIN + 20.0
    per_col = int((SHEET_H - MARGIN - 6.0 - top) // row_h) - 1
    per_page = per_col * 3
    for start in range(0, len(rows), per_page):
        writer.newPage()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(sh.pen(QColor(sh.look.line or brand.NAVY), 0.6))
        p.drawRect(sh.rect(MARGIN, MARGIN, SHEET_W - 2 * MARGIN, SHEET_H - 2 * MARGIN))
        p.setPen(navy)
        p.setFont(sh.font(4.2, True))
        sh.text(MARGIN + 4.0, MARGIN + 3.0, 200.0, 6.0, AL, f"HOLE TABLE   {model.name}")
        p.setPen(grey)
        p.setFont(sh.font(2.6))
        sh.text(MARGIN + 4.0, MARGIN + 10.0, 270.0, 5.0, AL, f"X ACROSS AND Y UP THE VIEW, IN MM: {corners}")
        for n, (view, tag, x, y, what) in enumerate(rows[start:start + per_page]):
            col, row = divmod(n, per_col)
            x0, y0 = MARGIN + 4.0 + col * col_w, top + (row + 1) * row_h
            if row == 0:
                p.setPen(navy)
                p.setFont(sh.font(2.6, True))
                for dx, w, flags, s in ((0.0, 14.0, AL, "VIEW"), (14.0, 9.0, AL, "TAG"), (23.0, 13.0, AR, "X"), (36.0, 13.0, AR, "Y"),
                                        (52.0, 38.0, AL, "SIZE")):
                    sh.text(x0 + dx, top, w, row_h, flags, s)
                p.setPen(grey)
                p.setFont(sh.font(2.6))
            for dx, w, flags, s in ((0.0, 14.0, AL, view), (14.0, 9.0, AL, tag), (23.0, 13.0, AR, num(x)), (36.0, 13.0, AR, num(y)),
                                    (52.0, 38.0, AL, what)):
                sh.text(x0 + dx, y0, w, row_h, flags, s)


def sheet_image(width_px: int, model: LoadedModel, profile: PrinterProfile, results: dict[str, RuleResult], rules: list[Rule],
                views: dict[str, bytes], drawing: Drawing | None = None, dims: dict[str, ViewDims] | None = None,
                datum: str = "bl", look: Look | None = None):
    """The sheet as a picture `width_px` wide: the picker's preview, drawn by the code that writes the PDF."""
    from PySide6.QtGui import QImage, QPainter
    k = width_px / SHEET_W
    img = QImage(int(width_px), int(round(SHEET_H * k)), QImage.Format.Format_ARGB32)
    img.fill(0xFFFFFFFF)
    painter = QPainter(img)
    try:
        paint_sheet(_Sheet(painter, k, look), model, profile, results, rules, views, drawing, dims, datum)
    finally:
        painter.end()
    return img


def view_image(width_px: int, height_px: int, view: View, dims: ViewDims, paper: tuple[float, float] = (150.0, 110.0),
               look: Look | None = None):
    """One view with its dimensions on a card `paper` mm across: what a level looks like, for the picker."""
    from PySide6.QtGui import QImage, QPainter
    k = min(width_px / paper[0], height_px / paper[1])
    img = QImage(int(width_px), int(height_px), QImage.Format.Format_ARGB32)
    img.fill(0xFFFFFFFF)
    painter = QPainter(img)
    try:
        sh = _Sheet(painter, k, look)
        aw, ah = width_px / k - 6.0, height_px / k - 6.0
        scale = min(aw / max(view.width, 1e-6), ah / max(view.height, 1e-6))
        placed = dimlayout.place(view, dims, scale, sh.measure)
        for _try in range(6):
            fit = min((aw - placed.left - placed.right) / max(view.width, 1e-6), (ah - placed.top - placed.bottom) / max(view.height, 1e-6))
            if fit >= scale - 1e-9 or fit <= 0:
                break
            scale = fit
            placed = dimlayout.place(view, dims, scale, sh.measure)
        w, h = view.width * scale, view.height * scale
        left = 3.0 + placed.left + max(0.0, aw - placed.left - placed.right - w) / 2
        top = 3.0 + placed.top + max(0.0, ah - placed.top - placed.bottom - h) / 2
        _line_view(sh, view, left, top, scale, dims.hidden, heavy=1.6)
        _marks(sh, placed, left, top)
    finally:
        painter.end()
    return img


def _line_view(sh: _Sheet, view: View, left: float, top: float, scale: float, hidden: bool = True, heavy: float = 1.0) -> None:
    """One orthographic view as lines, its top-left corner at (left, top) mm on the sheet: hidden edges dashed
    (when asked for), the seams of fillets thin, the visible edges thick over both, then the centre lines.
    `heavy` thickens the outline for a small card."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPainterPath
    p = sh.p
    u0, v1 = view.box[0], view.box[3]

    def path(lines) -> QPainterPath:
        q = QPainterPath()
        for line in lines:
            q.moveTo(sh.pt(left + (line[0][0] - u0) * scale, top + (v1 - line[0][1]) * scale))
            for u, v in line[1:]:
                q.lineTo(sh.pt(left + (u - u0) * scale, top + (v1 - v) * scale))
        return q

    def pen(colour: str, width: float, pattern: tuple[float, ...] | None = None):
        q = sh.pen(QColor(colour), width)
        q.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        q.setCapStyle(Qt.PenCapStyle.FlatCap if pattern else Qt.PenCapStyle.RoundCap)
        if pattern:
            q.setDashPattern([d / width for d in pattern])      # Qt counts a dash in pen widths
        return q

    over = CENTRE_OVER / scale
    centre = []
    for u, v, hw, hh in view.marks:
        centre.append(((u - hw - over, v), (u + hw + over, v)))
        centre.append(((u, v - hh - over), (u, v + hh + over)))
    for a, b in view.axes:
        t = (b - a) / max(float(np.linalg.norm(b - a)), 1e-9)
        centre.append((a - t * over, b + t * over))
    p.setBrush(Qt.BrushStyle.NoBrush)
    ink = sh.look.line                               # a chosen colour: its paler tints for the lesser lines
    c_vis, c_hid, c_smooth, c_centre = (ink, tint(ink, 0.45), tint(ink, 0.6), tint(ink, 0.25)) if ink else (INK, HIDDEN, SMOOTH, CENTRE)
    for lines, q in ((view.hidden if hidden else [], pen(c_hid, W_HIDDEN, DASHES)), (view.smooth, pen(c_smooth, W_THIN)),
                     (view.visible, pen(c_vis, W_VISIBLE * heavy)), (centre, pen(c_centre, W_THIN, CHAIN))):
        p.setPen(q)
        p.drawPath(path(lines))


def _marks(sh: _Sheet, placed: dimlayout.Placed, left: float, top: float) -> None:
    """A view's dimensions as dimlayout placed them, the view's box at (left, top) mm on the sheet."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPolygonF
    p = sh.p
    colour = QColor(sh.look.text or DIM)
    pen = sh.pen(colour, W_DIM)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    for x0, y0, x1, y1 in placed.lines:
        path.moveTo(sh.pt(left + x0, top + y0))
        path.lineTo(sh.pt(left + x1, top + y1))
    for poly in placed.polys:
        path.moveTo(sh.pt(left + poly[0][0], top + poly[0][1]))
        for x, y in poly[1:]:
            path.lineTo(sh.pt(left + x, top + y))
    p.drawPath(path)
    p.setBrush(colour)
    p.setPen(Qt.PenStyle.NoPen)
    for x, y, dx, dy in placed.arrows:                          # the tip at (x, y), pointing along (dx, dy)
        n = max(float(np.hypot(dx, dy)), 1e-9)
        dx, dy = dx / n, dy / n
        bx, by = x - dx * 1.6, y - dy * 1.6
        p.drawPolygon(QPolygonF([sh.pt(left + x, top + y), sh.pt(left + bx - dy * 0.32, top + by + dx * 0.32),
                                 sh.pt(left + bx + dy * 0.32, top + by - dx * 0.32)]))
    for x, y in placed.dots:
        p.drawEllipse(sh.pt(left + x, top + y), 0.45 * sh.k, 0.45 * sh.k)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(colour)
    p.setFont(sh.font(dimlayout.TH))
    flag = {"l": Qt.AlignmentFlag.AlignLeft, "c": Qt.AlignmentFlag.AlignHCenter, "r": Qt.AlignmentFlag.AlignRight}
    for t in [*placed.texts, *placed.tags]:
        flags = flag[t.align] | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextDontClip
        if t.rot == 0:
            p.drawText(sh.rect(left + t.x, top + t.y, t.w, t.h), flags, t.s)
        else:                                                   # reading upwards: turn about the box's centre
            p.save()
            p.translate(sh.pt(left + t.x + t.w / 2, top + t.y + t.h / 2))
            p.rotate(-90)
            p.drawText(QRectF(-t.h / 2 * sh.k, -t.w / 2 * sh.k, t.h * sh.k, t.w * sh.k), flags, t.s)
            p.restore()


def _projection_symbol(sh: _Sheet, x: float, y: float, first: bool, pen) -> None:
    """The projection symbol, 11 mm wide with its middle height at `y`: a cone cut short, seen from the side with
    its small end to the left, and the two circles it shows from that end. The circles are drawn on the right
    of the cone for first angle and on its left for third."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPolygonF
    p = sh.p
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    cone, rings = (x, x + 8.6) if first else (x + 5.6, x + 2.4)
    p.drawPolygon(QPolygonF([sh.pt(cone, y - 1.2), sh.pt(cone + 5.4, y - 2.4), sh.pt(cone + 5.4, y + 2.4), sh.pt(cone, y + 1.2)]))
    for r in (1.2, 2.4):
        p.drawEllipse(sh.pt(rings, y), r * sh.k, r * sh.k)


def _dim_line(sh: _Sheet, pen, colour, a: tuple[float, float], b: tuple[float, float], text: str,
              ext: tuple[float, float], horizontal: bool) -> None:
    """A picture view's overall size: extension lines from the part (between the two `ext` offsets), the dimension
    line with arrowheads, and the figure beside it (upright under a horizontal line, reading upwards beside a
    vertical one)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPolygonF
    p = sh.p
    p.setPen(pen)
    e0, e1 = ext
    if horizontal:
        sh.line(a[0], e0, a[0], e1)
        sh.line(b[0], e0, b[0], e1)
    else:
        sh.line(e0, a[1], e1, a[1])
        sh.line(e0, b[1], e1, b[1])
    sh.line(a[0], a[1], b[0], b[1])
    s = 1.4
    p.setBrush(colour)
    if horizontal:
        p.drawPolygon(QPolygonF([sh.pt(*a), sh.pt(a[0] + s, a[1] - s * 0.35), sh.pt(a[0] + s, a[1] + s * 0.35)]))
        p.drawPolygon(QPolygonF([sh.pt(*b), sh.pt(b[0] - s, b[1] - s * 0.35), sh.pt(b[0] - s, b[1] + s * 0.35)]))
    else:
        p.drawPolygon(QPolygonF([sh.pt(*a), sh.pt(a[0] - s * 0.35, a[1] + s), sh.pt(a[0] + s * 0.35, a[1] + s)]))
        p.drawPolygon(QPolygonF([sh.pt(*b), sh.pt(b[0] - s * 0.35, b[1] - s), sh.pt(b[0] + s * 0.35, b[1] - s)]))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(colour)
    p.setFont(sh.font(2.6))
    if horizontal:
        sh.text((a[0] + b[0]) / 2 - 15.0, a[1] + 0.6, 30.0, 4.0, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, text)
    else:
        p.save()
        p.translate(sh.pt(a[0] - 0.8, (a[1] + b[1]) / 2))
        p.rotate(-90)
        p.drawText(sh.rect(-15.0, -4.0, 30.0, 4.0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, text)
        p.restore()
