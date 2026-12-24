"""Where each dimension goes on paper (phase 3 of the schematics plan, 18/12/2026).

One view at a time, in millimetres of paper measured from the top-left corner of the view's own box (X to the
right, Y down). Everything is put outside the box so no figure sits on the drawing:

    under the view    the positions along it. Up to three are stacked from the datum, shortest nearest the part
                      (baseline). More than three become running dimensions from zero on one line (ordinate), whose
                      figures are spread apart where the places they measure are too close to label side by side.
    right of it       the positions up it, the same way.
    above it          the sizes, each on a leader. The leaders all rise at one angle and the note of the feature
                      furthest right sits lowest, so no leader crosses another or runs through a note. A note too
                      long for the room on its right turns to the left; a long one is broken at its commas.

Nothing here knows about Qt: the caller passes `measure`, which gives the width of a string in mm. The result is a
list of plain marks to draw and the room they take beyond the view's box, which is what sets the sheet's scale.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Callable

from layerwise.dimensions import ViewDims, num
from layerwise.drawing import View

TH = 2.6                    # height of a figure, mm
PITCH = TH + 0.7            # the least distance between two figures side by side
ROW0, ROW = 8.0, 6.0        # baseline: the first row's distance from the view, and from row to row
ORD = 7.0                   # ordinate: the line's distance from the view
STACK_MOST = 3              # more positions than this on a side: ordinate
GAP = 1.0                   # an extension line starts this far off what it measures
TIER0, LINE_H = 5.0, 3.6    # notes: the first one's height above the view, and the height of a line of text
LEADER_DEG = 58.0
WRAP = 42.0                 # a note wider than this is broken at its commas
_BREAKS = re.compile(r"(?<=,) | (?=\u2334)")         # where a note may be broken: after a comma, before a counterbore


@dataclass
class Text:
    x: float                # the box the text is drawn in (its footprint on paper, so already turned if rot)
    y: float
    w: float
    h: float
    s: str
    rot: int = 0            # 0, or -90: reading upwards
    align: str = "c"        # within the box along the reading direction: l, c or r


@dataclass
class Placed:
    lines: list[tuple[float, float, float, float]] = field(default_factory=list)
    polys: list[list[tuple[float, float]]] = field(default_factory=list)
    arrows: list[tuple[float, float, float, float]] = field(default_factory=list)     # tip x, tip y, pointing dx, dy
    dots: list[tuple[float, float]] = field(default_factory=list)
    texts: list[Text] = field(default_factory=list)
    leaders: list[tuple[float, float, float, float]] = field(default_factory=list)    # the sloping part of each leader
    tags: list[Text] = field(default_factory=list)                                   # hole table tags, beside their holes
    left: float = 0.0       # room taken beyond the view's box, mm
    right: float = 0.0
    top: float = 0.0
    bottom: float = 0.0
    ordinate: tuple[bool, bool] = (False, False)                                     # (under, at the side)


def spread(targets: list[float], pitch: float) -> list[float]:
    """Places for labels as near their targets as can be with `pitch` between neighbours, in the targets' order.
    Labels that would overlap are moved as one block, centred on where they wanted to be."""
    order = sorted(range(len(targets)), key=lambda i: targets[i])
    blocks: list[list[float]] = []                   # each block: the targets of its labels, in order
    first: list[float] = []                          # and where its first label sits
    for i in order:
        blocks.append([targets[i]])
        first.append(targets[i])
        while len(blocks) > 1 and first[-2] + len(blocks[-2]) * pitch > first[-1] + 1e-9:
            merged = blocks[-2] + blocks[-1]
            blocks[-2:] = [merged]
            first[-2:] = [sum(t - j * pitch for j, t in enumerate(merged)) / len(merged)]
    out = [0.0] * len(targets)
    k = 0
    for b, x0 in zip(blocks, first):
        for j in range(len(b)):
            out[order[k]] = x0 + j * pitch
            k += 1
    return out


def wrap(text: str, measure: Callable[[str], float]) -> list[str]:
    """A note as lines no wider than WRAP, broken only after a comma or before a counterbore symbol."""
    parts = _BREAKS.split(text)                      # each keeps its own comma
    if measure(text) <= WRAP or len(parts) == 1:
        return [text]
    lines, cur = [], ""
    for part in parts:
        trial = f"{cur} {part}" if cur else part
        if cur and measure(trial.rstrip(",") + ",") > WRAP:
            lines.append(cur)
            cur = part
        else:
            cur = trial
    return lines + [cur]


def place(view: View, dims: ViewDims, scale: float, measure: Callable[[str], float],
          room_left: float = 1e9, room_right: float = 1e9) -> Placed:
    """The marks for one view's dimensions. `room_left` and `room_right` are how far a note may reach beyond the
    view's box before it meets the edge of its cell."""
    u0, u1, v0, v1 = view.box
    W, H = (u1 - u0) * scale, (v1 - v0) * scale
    X = lambda u: (u - u0) * scale                   # noqa: E731
    Y = lambda v: (v1 - v) * scale                   # noqa: E731
    p = Placed()

    # ---- under the view
    hor = sorted((d for d in dims.linear if d.horizontal), key=lambda d: d.value)
    if hor:
        zero = X(dims.zero[0])
        starts = {id(d): (Y(d.start) if d.start is not None else H) + GAP for d in hor}
        if len(hor) <= STACK_MOST:
            last = H + ROW0 + ROW * (len(hor) - 1)
            p.lines.append((zero, H + GAP, zero, last + 1.5))
            for i, d in enumerate(hor):
                x, y = X(d.at), H + ROW0 + ROW * i
                p.lines.append((x, starts[id(d)], x, y + 1.5))
                _dim(p, zero, y, x, y, num(round(d.value, dims.decimals)), measure, True)
        else:
            y = H + ORD
            pts = [(zero, "0", H + GAP)] + [(X(d.at), num(round(d.value, dims.decimals)), starts[id(d)]) for d in hor]
            pts.sort(key=lambda t: t[0])
            p.lines.append((pts[0][0], y, pts[-1][0], y))
            p.dots.append((zero, y))
            for (x, s, y0), lx in zip(pts, spread([t[0] for t in pts], PITCH)):
                if abs(lx - x) < 0.05:
                    p.lines.append((x, y0, x, y + 0.8))
                else:
                    p.polys.append([(x, y0), (x, y - 3.5), (lx, y - 0.8), (lx, y + 0.8)])
                w = measure(s)
                p.texts.append(Text(lx - TH / 2, y + 1.4, TH, w, s, -90, "r"))
            p.ordinate = (True, p.ordinate[1])

    # ---- right of the view
    ver = sorted((d for d in dims.linear if not d.horizontal), key=lambda d: d.value)
    if ver:
        zero = Y(dims.zero[1])
        starts = {id(d): (X(d.start) if d.start is not None else W) + GAP for d in ver}
        if len(ver) <= STACK_MOST:
            last = W + ROW0 + ROW * (len(ver) - 1)
            p.lines.append((W + GAP, zero, last + 1.5, zero))
            for i, d in enumerate(ver):
                y, x = Y(d.at), W + ROW0 + ROW * i
                p.lines.append((starts[id(d)], y, x + 1.5, y))
                _dim(p, x, zero, x, y, num(round(d.value, dims.decimals)), measure, False)
        else:
            x = W + ORD
            pts = [(zero, "0", W + GAP)] + [(Y(d.at), num(round(d.value, dims.decimals)), starts[id(d)]) for d in ver]
            pts.sort(key=lambda t: t[0])
            p.lines.append((x, pts[0][0], x, pts[-1][0]))
            p.dots.append((x, zero))
            spots = spread([t[0] for t in pts], PITCH)
            for i in range(len(spots)):                  # none above the view's top: that room is the notes'
                spots[i] = max(spots[i], -1.0 + i * PITCH)
            for (y, s, x0), ly in zip(pts, spots):
                if abs(ly - y) < 0.05:
                    p.lines.append((x0, y, x + 0.8, y))
                else:
                    p.polys.append([(x0, y), (x - 3.5, y), (x - 0.8, ly), (x + 0.8, ly)])
                p.texts.append(Text(x + 1.4, ly - TH / 2, measure(s), TH, s, 0, "l"))
            p.ordinate = (p.ordinate[0], True)

    # ---- above the view: the notes, the one furthest right lowest
    notes = sorted(dims.notes, key=lambda n: -n.at[0])
    slope = math.tan(math.radians(LEADER_DEG))
    y_land = -TIER0
    turned: list = []
    for turn in (False, True):
        for n in (notes if not turn else turned):
            lines = wrap(n.text, measure)
            wide = max(measure(s) for s in lines)
            x, y = X(n.at[0]), Y(n.at[1])
            block = LINE_H * (len(lines) - 1)        # the first line sits on the shoulder, the rest go above it
            run = (y - y_land) / slope
            if not turn and x + run + 3.8 + wide > W + room_right and x - run - 3.8 - wide >= -room_left:
                turned.append(n)                     # no room on the right, room on the left: placed after the rest
                continue
            sign = -1.0 if turn else 1.0
            lx = x + sign * run
            p.leaders.append((x, y, lx, y_land))
            p.polys.append([(x, y), (lx, y_land), (lx + sign * 3.0, y_land)])
            p.arrows.append((x, y, x - lx, y - y_land))
            for i, s in enumerate(reversed(lines)):  # the last line on the shoulder, earlier ones stacked above
                tx = lx + sign * 3.8 if not turn else lx - 3.8 - wide
                p.texts.append(Text(tx, y_land - TH / 2 - LINE_H * i, wide, TH, s, 0, "l"))
            y_land -= block + 4.6
        if not turn:
            turned.sort(key=lambda n: n.at[0])       # turned notes: the one furthest left lowest

    # ---- hole table tags: beside each feature, up and to the right (inside the view: the one thing that is)
    for u, v, r, tag in dims.tags:
        off = r * scale * 0.72 + 0.3
        p.tags.append(Text(X(u) + off, Y(v) - off - TH, measure(tag), TH, tag, 0, "l"))

    # ---- the room all that takes beyond the box
    xs = [0.0, W] + [v for a in p.lines for v in (a[0], a[2])] + [q[0] for poly in p.polys for q in poly]
    ys = [0.0, H] + [v for a in p.lines for v in (a[1], a[3])] + [q[1] for poly in p.polys for q in poly]
    for t in p.texts:
        xs += [t.x, t.x + t.w]
        ys += [t.y, t.y + t.h]
    p.left, p.right = max(0.0, -min(xs)), max(0.0, max(xs) - W)
    p.top, p.bottom = max(0.0, -min(ys)), max(0.0, max(ys) - H)
    return p


def _dim(p: Placed, x0: float, y0: float, x1: float, y1: float, s: str, measure, horizontal: bool) -> None:
    """One baseline dimension between (x0, y0), on the datum's line, and (x1, y1): the line, two arrowheads and
    the figure. Too short for its figure, the arrows go outside and the figure beyond the far end."""
    w = measure(s)
    span = abs(x1 - x0) if horizontal else abs(y1 - y0)
    p.lines.append((x0, y0, x1, y1))
    if horizontal:
        d = 1.0 if x1 >= x0 else -1.0
        if span >= w + 5.0:
            p.arrows += [(x0, y0, -d, 0.0), (x1, y1, d, 0.0)]
            p.texts.append(Text((x0 + x1) / 2 - w / 2, y0 - TH - 0.5, w, TH, s))
        else:
            p.lines += [(x0 - d * 3.0, y0, x0, y0), (x1, y1, x1 + d * 3.0, y1)]
            p.arrows += [(x0, y0, d, 0.0), (x1, y1, -d, 0.0)]
            p.texts.append(Text(x1 + d * 3.6 if d > 0 else x1 - 3.6 - w, y0 - TH / 2, w, TH, s, 0, "l" if d > 0 else "r"))
    else:
        d = 1.0 if y1 >= y0 else -1.0
        if span >= w + 5.0:
            p.arrows += [(x0, y0, 0.0, -d), (x1, y1, 0.0, d)]
            p.texts.append(Text(x0 - TH - 0.5, (y0 + y1) / 2 - w / 2, TH, w, s, -90))
        else:
            p.lines += [(x0, y0 - d * 3.0, x0, y0), (x1, y1, x1, y1 + d * 3.0)]
            p.arrows += [(x0, y0, 0.0, d), (x1, y1, 0.0, -d)]
            p.texts.append(Text(x0 - TH / 2, y1 + d * 3.6 if d > 0 else y1 - 3.6 - w, TH, w, s, -90, "r" if d > 0 else "l"))


def clashes(p: Placed, tol: float = 0.15) -> list[tuple[str, str]]:
    """Pairs of figures or notes whose boxes overlap: there should be none."""
    out = []
    for i, a in enumerate(p.texts):
        for b in p.texts[i + 1:]:
            if a.x + tol < b.x + b.w and b.x + tol < a.x + a.w and a.y + tol < b.y + b.h and b.y + tol < a.y + a.h:
                out.append((a.s, b.s))
    return out


def crossings(p: Placed) -> int:
    """How many pairs of leaders cross: there should be none."""
    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    n = 0
    for i, a in enumerate(p.leaders):
        for b in p.leaders[i + 1:]:
            a0, a1, b0, b1 = (a[0], a[1]), (a[2], a[3]), (b[0], b[1]), (b[2], b[3])
            if side(a0, a1, b0) * side(a0, a1, b1) < -1e-9 and side(b0, b1, a0) * side(b0, b1, a1) < -1e-9:
                n += 1
    return n
