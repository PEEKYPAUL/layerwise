"""Generate the LayerWise branding assets (icon, lockup, .ico) in the CDG 3D TECH palette.

Run:  python tools/make_branding.py
Writes into assets/branding/ and assets/layerwise.ico. Pure Pillow, no SVG renderer needed.

The mark: four print layers stacked so each one steps out by exactly its own pitch,
which makes the left edge a 45 degree staircase (rule 01 of the DfAM sheet). Colours run
CDG navy at the bottom up to CDG sky at the top.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "branding"
OUT.mkdir(parents=True, exist_ok=True)

# CDG 3D TECH palette (same values as the CDG Mesh Fixer Brand class)
NAVY = (0x14, 0x2A, 0x79)
BLUE = (0x54, 0x7F, 0xBC)
SKY = (0x6E, 0xC1, 0xE4)
GREY = (0x60, 0x60, 0x60)
LIGHT = (0xAD, 0xAD, 0xAD)
TRACK = (0xE9, 0xEE, 0xF6)
WHITE = (0xFF, 0xFF, 0xFF)

LAYER_COLOURS = [NAVY, (0x2F, 0x55, 0xA4), BLUE, SKY]   # bottom -> top
# On a navy background the bottom layer would vanish, so the dark lockup uses a lighter ramp.
LAYER_COLOURS_DARK = [(0x3B, 0x63, 0xB5), BLUE, SKY, (0xB4, 0xE1, 0xF3)]

SS = 4  # supersample factor for antialiasing


def _font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    """Montserrat if installed (CDG site font), else Segoe UI, else Bahnschrift, else default."""
    candidates = [
        ("Montserrat-Bold.ttf" if bold else "Montserrat-Regular.ttf"),
        ("segoeuib.ttf" if bold else "segoeui.ttf"),
        "bahnschrift.ttf",
    ]
    font_dirs = [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
                 Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"]
    for name in candidates:
        for d in font_dirs:
            p = d / name
            if p.exists():
                return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


# ---------------------------------------------------------------- the mark ----
def mark_geometry(canvas: int):
    """Return (layer_w, layer_h, gap, step, x0, y0) for a mark that fills `canvas` px square.

    Nominal design is on a 512 grid: layers 220 x 68, gap 12, step 80 (= h + gap, so 45 deg).
    """
    s = canvas / 512.0
    w, h, gap = 220 * s, 68 * s, 12 * s
    step = h + gap
    n = len(LAYER_COLOURS)
    total_w = w + step * (n - 1)
    total_h = h * n + gap * (n - 1)
    x0 = (canvas - total_w) / 2
    y0 = (canvas - total_h) / 2
    return w, h, gap, step, x0, y0


def draw_mark(canvas: int, bg=None, colours=None) -> Image.Image:
    colours = colours or LAYER_COLOURS
    big = canvas * SS
    img = Image.new("RGBA", (big, big), (bg + (255,)) if bg else (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w, h, gap, step, x0, y0 = mark_geometry(big)
    radius = h * 0.22
    n = len(colours)
    for i, col in enumerate(colours):
        # i = 0 is the bottom layer, drawn lowest and furthest left
        row = n - 1 - i
        x = x0 + step * i
        y = y0 + row * (h + gap)
        d.rounded_rectangle([x, y, x + w, y + h], radius=radius, fill=col + (255,))
    return img.resize((canvas, canvas), Image.LANCZOS)


def mark_svg() -> str:
    w, h, gap, step, x0, y0 = mark_geometry(512)
    r = h * 0.22
    n = len(LAYER_COLOURS)
    rects = []
    for i, col in enumerate(LAYER_COLOURS):
        row = n - 1 - i
        x = x0 + step * i
        y = y0 + row * (h + gap)
        rects.append(f'  <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r:.1f}" fill="#{col[0]:02X}{col[1]:02X}{col[2]:02X}"/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">\n'
            '  <title>LayerWise mark</title>\n' + "\n".join(rects) + "\n</svg>\n")


# -------------------------------------------------------------- the lockup ----
def draw_lockup(width: int = 1800, dark: bool = False) -> Image.Image:
    """Horizontal lockup: mark on the left, 'LayerWise' wordmark + 'DfAM CHECKER' line."""
    bg = NAVY if dark else WHITE
    word1 = WHITE if dark else NAVY
    word2 = SKY if dark else BLUE
    sub = TRACK if dark else GREY

    height = int(width * 0.30)
    big_w, big_h = width * SS, height * SS
    # The dark lockup sits on whatever dark surface the app draws, so it has no background of its own
    img = Image.new("RGBA", (big_w, big_h), (0, 0, 0, 0) if dark else bg)
    d = ImageDraw.Draw(img)

    mark_px = int(big_h * 0.78)
    mark = draw_mark(mark_px, colours=LAYER_COLOURS_DARK if dark else None)
    pad = int(big_h * 0.11)
    img.paste(mark, (pad, (big_h - mark_px) // 2), mark)

    f_word = _font(int(big_h * 0.46))
    f_sub = _font(int(big_h * 0.115))

    tx = pad + mark_px + int(big_h * 0.04)
    layer_box = d.textbbox((0, 0), "Layer", font=f_word)
    wise_box = d.textbbox((0, 0), "Wise", font=f_word)
    sub_text = "D f A M   C H E C K E R"
    sub_box = d.textbbox((0, 0), sub_text, font=f_sub)

    word_h = layer_box[3] - layer_box[1]
    sub_h = sub_box[3] - sub_box[1]
    block_h = word_h + int(big_h * 0.06) + sub_h
    ty = (big_h - block_h) // 2 - layer_box[1]

    d.text((tx, ty), "Layer", font=f_word, fill=word1)
    d.text((tx + layer_box[2] - layer_box[0], ty), "Wise", font=f_word, fill=word2)
    sy = ty + layer_box[1] + word_h + int(big_h * 0.06) - sub_box[1]
    d.text((tx + int(big_h * 0.012), sy), sub_text, font=f_sub, fill=sub)

    return img.resize((width, height), Image.LANCZOS)


def lockup_svg() -> str:
    mark = mark_svg().splitlines()[2:-1]  # the rects only
    rects = "\n".join("    " + line.strip() for line in mark)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1800 540" width="1800" height="540">
  <title>LayerWise</title>
  <style>
    .word {{ font-family: Montserrat, "Segoe UI", Arial, sans-serif; font-weight: 700; font-size: 248px; }}
    .sub  {{ font-family: Montserrat, "Segoe UI", Arial, sans-serif; font-weight: 700; font-size: 62px; letter-spacing: 14px; }}
  </style>
  <g transform="translate(60,60) scale(0.82)">
{rects}
  </g>
  <text class="word" x="520" y="300">
    <tspan fill="#142A79">Layer</tspan><tspan fill="#547FBC">Wise</tspan>
  </text>
  <text class="sub" x="528" y="400" fill="#606060">DfAM CHECKER</text>
</svg>
'''


# ---------------------------------------------------------------------- main ----
def main() -> None:
    (OUT / "layerwise-icon.svg").write_text(mark_svg(), encoding="utf-8")
    (OUT / "layerwise-logo.svg").write_text(lockup_svg(), encoding="utf-8")

    for px in (1024, 512, 256, 128):
        draw_mark(px).save(OUT / f"layerwise-icon-{px}.png")
    draw_mark(512, bg=WHITE).save(OUT / "layerwise-icon-512-white.png")
    draw_mark(512, bg=NAVY).save(OUT / "layerwise-icon-512-navy.png")

    draw_lockup(1800, dark=False).save(OUT / "layerwise-logo.png")
    draw_lockup(1800, dark=True).save(OUT / "layerwise-logo-dark.png")

    # Windows icon: every size Explorer and the taskbar ask for
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    base = draw_mark(256)
    base.save(ROOT / "assets" / "layerwise.ico", format="ICO",
              sizes=[(s, s) for s in sizes],
              append_images=[draw_mark(s) for s in sizes if s != 256])

    print("wrote", sorted(p.name for p in OUT.iterdir()), "and assets/layerwise.ico")


if __name__ == "__main__":
    sys.exit(main())
