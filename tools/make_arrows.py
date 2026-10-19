"""Generate the small chevron PNGs the stylesheet uses for spin-box and dropdown arrows.

Run:  python tools/make_arrows.py
Writes assets/ui/arrow-{up,down}-{navy,light}.png (10 x 6 px at 4x supersampling). Qt's stylesheet engine
drops the native arrows as soon as a border is styled, so it needs images of its own.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "assets" / "ui"
OUT.mkdir(parents=True, exist_ok=True)

W, H, SS = 10, 6, 8
COLOURS = {"navy": (0x14, 0x2A, 0x79), "light": (0xD5, 0xD8, 0xDE)}


def chevron(colour: tuple[int, int, int], up: bool) -> Image.Image:
    img = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x0, x1, xm = 1 * SS, (W - 1) * SS, W * SS / 2
    y_top, y_bot = 1 * SS, (H - 1) * SS
    pts = [(x0, y_top), (xm, y_bot), (x1, y_top)] if not up else [(x0, y_bot), (xm, y_top), (x1, y_bot)]
    d.line(pts, fill=colour + (255,), width=int(1.6 * SS), joint="curve")
    return img.resize((W, H), Image.Resampling.LANCZOS)


for name, col in COLOURS.items():
    for up in (True, False):
        chevron(col, up).save(OUT / f"arrow-{'up' if up else 'down'}-{name}.png")
print("wrote", sorted(p.name for p in OUT.iterdir()))
