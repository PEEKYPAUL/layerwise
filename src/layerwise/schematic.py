"""The schematics PDF: a one-page A4 landscape drawing sheet of the part as it sits (Paul, 09/12/2026).

Third-angle layout: TOP above FRONT on the left, RIGHT beside FRONT, ISOMETRIC top right. The three orthographic
views share one paper scale (stated in the title block) and carry overall dimensions in mm. A STEP part is drawn
as lines (drawing.py, 18/12/2026): the kernel's visible edges thick, its hidden edges dashed, the seams of fillets
thin, and a centre line on every hole, boss and slot, all as vectors. A mesh has no solid to project, so its three
views are still pictures, measured off the part's silhouette in each capture; the isometric is a picture for both.
The title block names the part, the date and the printer profile; the notes
box lists each check's verdict. Drawn with QPainter straight onto a QPdfWriter. The layout is worked out in
millimetres and converted to device pixels at the writer's resolution; the painter itself is NOT scaled, because
text drawn through a scaled painter is hinted at its tiny nominal size first (the full stops vanished).
"""
from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

import numpy as np

from layerwise import APP_NAME, __version__, brand
from layerwise.drawing import Drawing, View
from layerwise.model import LoadedModel
from layerwise.report import SEVERITY_LABEL
from layerwise.rules import PrinterProfile, Rule, RuleResult, Severity

SHEET_W, SHEET_H = 297.0, 210.0                        # A4 landscape, mm
MARGIN = 8.0
STRIP_H = 26.0                                         # title block + notes along the bottom
TITLE_W = 112.0
VIEW_ORDER = ("top", "front", "right", "iso")
# view key -> (horizontal dimension axis, vertical dimension axis), as indices into model.size
DIMS = {"top": (0, 1), "front": (0, 2), "right": (1, 2)}
LABELS = {"top": "TOP", "front": "FRONT", "right": "RIGHT", "iso": "ISOMETRIC"}
# the line views: colour, and width in mm of paper (thick for the outline, thin for the rest, as on any drawing)
INK, HIDDEN, SMOOTH, CENTRE = "#16224A", "#7D879B", "#A7AEBB", "#4A4F57"
W_VISIBLE, W_HIDDEN, W_THIN = 0.35, 0.18, 0.13
DASHES = (2.0, 1.0)                                     # hidden edges: mm of dash, mm of gap
CHAIN = (4.0, 0.8, 0.8, 0.8)                            # centre lines: long dash, gap, short dash, gap
CENTRE_OVER = 2.0                                       # mm of paper a centre line runs past its feature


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


class _Sheet:
    """A QPainter on a QPdfWriter addressed in millimetres."""

    def __init__(self, path: Path, title: str) -> None:
        from PySide6.QtCore import QMarginsF
        from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
        self.writer = QPdfWriter(str(path))
        self.writer.setTitle(title)
        self.writer.setCreator(f"{APP_NAME} {__version__}")
        self.writer.setResolution(300)
        self.writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Landscape,
                                              QMarginsF(0, 0, 0, 0)))
        self.k = self.writer.resolution() / 25.4       # device pixels per mm
        self.p = QPainter(self.writer)
        self.p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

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


def build_schematic(path: str | Path, model: LoadedModel, profile: PrinterProfile, results: dict[str, RuleResult],
                    rules: list[Rule], views: dict[str, bytes], drawing: Drawing | None = None) -> Path:
    """`views` holds the captured pictures (PNG bytes by view key). With `drawing` (a STEP part) the top, front
    and right views are drawn from its lines and only the isometric picture is used."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage

    path = Path(path)
    sh = _Sheet(path, f"{model.name} schematic")
    p = sh.p
    try:
        navy, grey, light = QColor(brand.NAVY), QColor("#4A4F57"), QColor("#9AA0A8")
        thin, frame_pen, dim_pen = sh.pen(navy, 0.25), sh.pen(navy, 0.6), sh.pen(grey, 0.2)
        AL = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        # ---- frame and the strip along the bottom
        fx0, fy0, fx1, fy1 = MARGIN, MARGIN, SHEET_W - MARGIN, SHEET_H - MARGIN
        strip_y = fy1 - STRIP_H
        p.setPen(frame_pen)
        p.drawRect(sh.rect(fx0, fy0, fx1 - fx0, fy1 - fy0))
        sh.line(fx0, strip_y, fx1, strip_y)
        sh.line(fx1 - TITLE_W, strip_y, fx1 - TITLE_W, fy1)

        # ---- the four cells (third angle: TOP over FRONT, RIGHT beside FRONT, ISO top right)
        mid_x = fx0 + (fx1 - fx0) * 0.5
        mid_y = fy0 + (strip_y - fy0) * 0.5
        cells = {                                      # (x, y, w, h) in mm
            "top": (fx0, fy0, mid_x - fx0, mid_y - fy0),
            "front": (fx0, mid_y, mid_x - fx0, strip_y - mid_y),
            "right": (mid_x, mid_y, fx1 - mid_x, strip_y - mid_y),
            "iso": (mid_x, fy0, fx1 - mid_x, mid_y - fy0),
        }
        p.setPen(thin)
        sh.line(mid_x, fy0, mid_x, strip_y)
        sh.line(fx0, mid_y, fx1, mid_y)

        size = np.asarray(model.size, dtype=float)
        decoded = {v: silhouette(png) for v, png in views.items()}
        PAD, DIM_ROOM, LABEL_ROOM = 5.0, 13.0, 7.0

        def avail(cell, dims: bool) -> tuple[float, float, float, float]:
            x, y, w, h = cell
            x, y, w, h = x + PAD, y + PAD + LABEL_ROOM, w - 2 * PAD, h - 2 * PAD - LABEL_ROOM
            if dims:
                w, h = w - DIM_ROOM, h - DIM_ROOM
            return x, y, w, h

        def px_per_mm(v: str) -> float:
            ax_h, ax_v = DIMS[v]
            _img, (x0, y0, x1, y1) = decoded[v]
            return max((x1 - x0) / max(size[ax_h], 1e-6), (y1 - y0) / max(size[ax_v], 1e-6))

        # one paper scale (paper mm per model mm) that fits all three orthographic views in their cells
        scale = None
        if drawing is not None:
            for v in DIMS:
                _ax, _ay, aw, ah = avail(cells[v], True)
                k_v = min(aw / max(drawing.views[v].width, 1e-6), ah / max(drawing.views[v].height, 1e-6))
                scale = k_v if scale is None else min(scale, k_v)
        for v in DIMS:
            if drawing is not None or v not in decoded or decoded[v][1] is None:
                continue
            img = decoded[v][0]
            h, w = img.shape[:2]
            ppm = px_per_mm(v)
            _ax, _ay, aw, ah = avail(cells[v], True)
            k_v = min(aw * ppm / w, ah * ppm / h)
            scale = k_v if scale is None else min(scale, k_v)
        if scale is None:
            scale = 1.0

        def draw_view(v: str) -> None:
            cx, cy, cw, ch = cells[v]
            p.setPen(navy)
            p.setFont(sh.font(3.2, True))
            sh.text(cx + PAD, cy + PAD, cw - 2 * PAD, 4.0, AL, LABELS[v])
            if drawing is not None and v in DIMS:
                view = drawing.views[v]
                ax, ay, aw, ah = avail(cells[v], True)
                draw_w, draw_h = view.width * scale, view.height * scale
                left, top = ax + (aw - draw_w) / 2, ay + (ah - draw_h) / 2
                _line_view(sh, view, left, top, scale)
                sx1, sy1 = left + draw_w, top + draw_h
                _dim_line(sh, dim_pen, grey, (left, sy1 + 6.0), (sx1, sy1 + 6.0), f"{view.width:.1f}",
                          (sy1 + 1.0, sy1 + 7.5), True)
                _dim_line(sh, dim_pen, grey, (sx1 + 6.0, top), (sx1 + 6.0, sy1), f"{view.height:.1f}",
                          (sx1 + 1.0, sx1 + 7.5), False)
                return
            if v not in decoded:
                return
            img, box = decoded[v]
            h, w = img.shape[:2]
            ax, ay, aw, ah = avail(cells[v], v in DIMS)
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

        # ---- notes box (left of the strip): each check's verdict in two columns
        nx0, ny0 = fx0 + 3.0, strip_y + 2.0
        p.setPen(navy)
        p.setFont(sh.font(3.0, True))
        sh.text(nx0, ny0, 40.0, 4.0, AL, "NOTES")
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
        inv = 1.0 / scale if scale > 0 else 0.0
        scale_text = f"SCALE 1:{inv:.3g}" if inv >= 1.0 else f"SCALE {scale:.3g}:1"
        sh.text(tx0 + 3.0, ty0 + STRIP_H / 2 + 1.0, TITLE_W * 0.5 - 4.0, STRIP_H / 2 - 2.0, AL,
                f"SIZE {x:.1f} x {y:.1f} x {z:.1f} mm\n{scale_text}   THIRD ANGLE\nALL DIMENSIONS IN MM")
        sh.text(tx0 + TITLE_W * 0.5 + 3.0, ty0 + STRIP_H / 2 + 1.0, TITLE_W * 0.5 - 4.0, STRIP_H / 2 - 2.0, AL,
                f"{datetime.now().strftime('%d/%m/%Y %H:%M')}\n{profile.layer_height_mm:g} mm layers, "
                f"{profile.nozzle_mm:g} mm nozzle\n{APP_NAME} {__version__}  |  CDG 3D TECH")
    finally:
        p.end()
    return path


def _line_view(sh: _Sheet, view: View, left: float, top: float, scale: float) -> None:
    """One orthographic view as lines, its top-left corner at (left, top) mm on the sheet: hidden edges dashed,
    the seams of fillets thin, the visible edges thick over both, then the centre lines."""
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
    for lines, q in ((view.hidden, pen(HIDDEN, W_HIDDEN, DASHES)), (view.smooth, pen(SMOOTH, W_THIN)),
                     (view.visible, pen(INK, W_VISIBLE)), (centre, pen(CENTRE, W_THIN, CHAIN))):
        p.setPen(q)
        p.drawPath(path(lines))


def _dim_line(sh: _Sheet, pen, colour, a: tuple[float, float], b: tuple[float, float], text: str,
              ext: tuple[float, float], horizontal: bool) -> None:
    """A dimension in mm: extension lines from the part (between the two `ext` offsets), the dimension line with
    arrowheads, and the figure beside it (upright under a horizontal line, reading upwards beside a vertical one)."""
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
