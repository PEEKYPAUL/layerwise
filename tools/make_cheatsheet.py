"""Cut the ten rule panels out of Paul's DFAM Cheat Sheet for the hover tips.

    .venv\\Scripts\\python.exe tools\\make_cheatsheet.py [--svg <editable.svg>] [--png <A3 export.png>]

The editable SVG (1680 x 1188 units) holds one rounded rectangle per rule panel (fill #F3F5F8). The A3 PNG
export is the same drawing at 2481 x 1754, so each panel's SVG rectangle scaled by 2481 / 1680 crops the
rendered picture, fonts and all (rendering the SVG here would substitute Chakra Petch, which the box lacks).
Panels are numbered in reading order: three, three, two, two. Output: assets/cheatsheet/rule_NN.png, each
downscaled to 720 px wide (the tip shows them at about 340 px, so that is 2x for high-DPI screens).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DESK = Path(r"C:\Users\PaulSharman\OneDrive - Concurrent Design Group\Desktop")
DEFAULT_SVG = DESK / "DFAM Cheat Sheet - A3 Landscape (editable).svg"
DEFAULT_PNG = DESK / "DFAM Cheat Sheet - A3 Landscape.png"
PANEL_FILL = "#F3F5F8"
OUT_WIDTH = 720


def panels(svg_text: str) -> list[tuple[float, float, float, float]]:
    out = []
    for m in re.finditer(r'<rect\s+([^>]*)/?>', svg_text):
        attrs = dict(re.findall(r'(\w[\w-]*)="([^"]*)"', m.group(1)))
        if attrs.get("fill", "").upper() != PANEL_FILL:
            continue
        try:
            r = tuple(float(attrs[k]) for k in ("x", "y", "width", "height"))
        except (KeyError, ValueError):
            continue
        if r[2] >= 300:                      # the two small chips in the header share the fill
            out.append(r)
    # reading order: by row (y) then column (x); rows are > 100 units apart
    out.sort(key=lambda r: (round(r[1] / 100), r[0]))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--svg", type=Path, default=DEFAULT_SVG)
    ap.add_argument("--png", type=Path, default=DEFAULT_PNG)
    ap.add_argument("--out", type=Path, default=ROOT / "assets" / "cheatsheet")
    args = ap.parse_args()
    svg = args.svg.read_text(encoding="utf-8", errors="replace")
    m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg)
    if not m:
        print("no viewBox in the SVG")
        return 1
    vw, vh = float(m.group(1)), float(m.group(2))
    rects = panels(svg)
    if len(rects) != 10:
        print(f"expected 10 panels with fill {PANEL_FILL}, found {len(rects)}")
        return 1
    im = Image.open(args.png).convert("RGB")
    sx, sy = im.width / vw, im.height / vh
    args.out.mkdir(parents=True, exist_ok=True)
    for i, (x, y, w, h) in enumerate(rects, start=1):
        pad = 2.0
        box = (int((x + pad) * sx), int((y + pad) * sy), int((x + w - pad) * sx), int((y + h - pad) * sy))
        crop = im.crop(box)
        scale = OUT_WIDTH / crop.width
        crop = crop.resize((OUT_WIDTH, max(1, round(crop.height * scale))), Image.LANCZOS)
        dest = args.out / f"rule_{i:02d}.png"
        crop.save(dest, optimize=True)
        print(f"{dest.name}: svg ({x:.0f},{y:.0f}) {w:.0f}x{h:.0f} -> {crop.width}x{crop.height} px, {dest.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
