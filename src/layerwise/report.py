"""HTML report export: one self-contained file the designer can open anywhere.

Everything is inline (CSS, the logo and the viewport screenshots as base64 PNG) so the report
can be mailed or dropped on a share with nothing else alongside it. Colours come from brand.py
so it matches the app and the CDG site.
"""
from __future__ import annotations

import base64
import html
import io
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from layerwise import APP_NAME, __version__, brand

# Reports are paper: always the light palette whatever theme the app is showing
L = brand.THEMES["light"]
from layerwise.model import LoadedModel
from layerwise.rules import PrinterProfile, Rule, RuleResult, Severity

SEVERITY_COLOUR = {
    Severity.OK: brand.OK,
    Severity.WARN: brand.WARN,
    Severity.FAIL: brand.FAIL,
    Severity.NEUTRAL: L["LIGHT_GREY"],
    Severity.SUPPORT: L["SUPPORT"],
}
SEVERITY_LABEL = {Severity.OK: "OK", Severity.WARN: "Struggles", Severity.FAIL: "Fails", Severity.NEUTRAL: "n/a",
                  Severity.SUPPORT: "Needs support"}


@dataclass
class PreviewInfo:
    """The G-code preview for the report: one capture plus what Orca was asked for and what it produced."""
    png: bytes
    settings: str                      # "4 walls · 5 top · 5 bottom · gyroid 30%"
    generator: str                     # "OrcaSlicer 2.4.2"
    seconds: float
    layers: int
    moves: int
    lengths: dict[str, float]          # feature -> mm
    colours: dict[str, str]            # feature -> hex


@dataclass
class Screenshot:
    caption: str
    png: bytes
    view: str = ""


# (viewport view key, caption) sets used by the two exports
VIEWS_HTML = (("iso", "Isometric"), ("under", "From below"))
VIEWS_PDF = (("iso", "Isometric"), ("top", "Top"), ("under", "From below"), ("front", "Front"), ("back", "Back"),
             ("left", "Left"), ("right", "Right"))
VIEWS_RULE = (("iso", "Isometric"), ("under", "From below"))


def default_path(model: LoadedModel) -> Path:
    """<model>_layerwise_report.html next to the model file."""
    return model.path.with_name(model.path.stem + "_layerwise_report.html")


def default_pdf_path(model: LoadedModel) -> Path:
    return model.path.with_name(model.path.stem + "_layerwise_report.pdf")


def worst_coloured_rule(results: dict[str, RuleResult]) -> str:
    """The rule whose colouring tells the most: the highest severity, then the most triangles at it."""
    best, best_key = "", None
    for rid, r in results.items():
        if r.categories is None:
            continue
        key = (int(r.worst), r.counts.get(r.worst, 0))
        if best_key is None or key > best_key:
            best, best_key = rid, key
    return best


def combined_result(results: dict[str, RuleResult]) -> RuleResult | None:
    """One result that paints every face by the worst thing any check found on it, with all findings listed
    (failures first). None when no check produced per-face categories."""
    from dataclasses import replace
    cats = None
    for r in results.values():
        if r.categories is None:
            continue
        c = np.asarray(r.categories, dtype=np.int8)
        cats = c.copy() if cats is None else np.maximum(cats, c)
    if cats is None:
        return None
    # A face no check had anything to say about is fine, not "n/a": the model reads green where it is clean
    cats = np.where(cats < 0, int(Severity.OK), cats).astype(np.int8)
    findings = []
    for rid, r in sorted(results.items()):
        for f in r.findings:
            findings.append(replace(f, title=f"{rid}  {f.title}"))
    findings.sort(key=lambda f: -int(f.severity))
    n_fail, n_warn = int((cats == Severity.FAIL).sum()), int((cats == Severity.WARN).sum())
    worst = Severity(int(cats.max())) if cats.max() >= 0 else Severity.OK
    checks = len([r for r in results.values() if r.categories is not None])
    summary = f"Worst of {checks} checks per face: {n_fail} triangles fail, {n_warn} struggle. Pick one check above for its advice."
    return RuleResult(rule_id="all", summary=summary, categories=cats, findings=findings, worst=worst)


def coloured_label(coloured_by: str, rules: list[Rule]) -> str:
    if coloured_by == "all":
        return "all checks (worst result per face)"
    for r in rules:
        if r.id == coloured_by:
            return f"{r.id} {r.title}"
    return ""


def png_bytes(plotter, crop_to: np.ndarray | None = None, margin: float = 0.18, aspect: float = 4 / 3) -> bytes:
    """Render the plotter and return the frame as PNG bytes.

    With `crop_to` (world-space (2, 3) bounds, normally the model's), the frame is cropped to where
    those bounds land on screen, padded by `margin` and widened or heightened to `aspect`, so every
    view in a report is framed on the part rather than on the whole viewport.
    """
    from PIL import Image
    img = np.asarray(plotter.screenshot(return_img=True))
    h, w = img.shape[:2]
    if crop_to is not None:
        box = _screen_box(plotter, np.asarray(crop_to, dtype=float), w, h)
        if box is not None:
            x0, y0, x1, y1 = box
            bw, bh = x1 - x0, y1 - y0
            x0, x1 = x0 - margin * bw, x1 + margin * bw
            y0, y1 = y0 - margin * bh, y1 + margin * bh
            bw, bh = x1 - x0, y1 - y0
            if bw / max(bh, 1e-6) < aspect:         # too tall: widen
                extra = bh * aspect - bw
                x0, x1 = x0 - extra / 2, x1 + extra / 2
            else:                                   # too wide: heighten
                extra = bw / aspect - bh
                y0, y1 = y0 - extra / 2, y1 + extra / 2
            # keep the box inside the frame by sliding it, then clamping
            if x0 < 0:
                x1, x0 = x1 - x0, 0
            if y0 < 0:
                y1, y0 = y1 - y0, 0
            if x1 > w:
                x0, x1 = max(x0 - (x1 - w), 0), w
            if y1 > h:
                y0, y1 = max(y0 - (y1 - h), 0), h
            img = img[int(y0):int(np.ceil(y1)), int(x0):int(np.ceil(x1))]
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _screen_box(plotter, bounds: np.ndarray, w: int, h: int) -> tuple[float, float, float, float] | None:
    """Pixel box (x0, y0, x1, y1, image rows top-down) covering the eight corners of `bounds`."""
    from vtkmodules.vtkRenderingCore import vtkCoordinate
    lo, hi = bounds
    corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    coord = vtkCoordinate()
    coord.SetCoordinateSystemToWorld()
    pts = []
    for c in corners:
        coord.SetValue(float(c[0]), float(c[1]), float(c[2]))
        dx, dy = coord.GetComputedDoubleDisplayValue(plotter.renderer)
        pts.append((dx, h - dy))                    # VTK display y runs bottom-up
    pts = np.asarray(pts)
    if not np.all(np.isfinite(pts)):
        return None
    x0, y0 = pts.min(axis=0)
    x1, y1 = pts.max(axis=0)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return None
    return float(x0), float(y0), float(x1), float(y1)


# ---- building ----------------------------------------------------------------------------------
def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _logo_tag() -> str:
    if not brand.LOGO_PATH.exists():
        return f'<span class="wordmark">{_e(APP_NAME)}</span>'
    return f'<img class="logo" src="data:image/png;base64,{_b64(brand.LOGO_PATH.read_bytes())}" alt="{_e(APP_NAME)}">'


def _dot(sev: Severity) -> str:
    return f'<span class="dot" style="background:{SEVERITY_COLOUR[sev]}" title="{SEVERITY_LABEL[sev]}"></span>'


def _css() -> str:
    return f"""
    :root {{
      --navy: {brand.NAVY}; --blue: {brand.BLUE}; --sky: {brand.SKY}; --grey: {L["GREY"]};
      --light: {L["LIGHT_GREY"]}; --track: {L["TRACK"]}; --panel: {L["PANEL"]}; --paper: {L["PAPER"]};
      --ok: {brand.OK}; --warn: {brand.WARN}; --fail: {brand.FAIL}; --neutral: {L["NEUTRAL"]};
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; background: var(--panel); color: var(--grey);
      font-family: {brand.BODY_FONT}; font-size: 14px; line-height: 1.5;
    }}
    h1, h2, h3, .wordmark, .stat .n {{ font-family: {brand.HEADING_FONT}; color: var(--navy); }}
    .page {{ max-width: 1080px; margin: 0 auto; padding: 28px 24px 48px; }}
    header {{
      background: var(--paper); border: 1px solid var(--track); border-top: 6px solid var(--navy);
      border-radius: 8px; padding: 22px 26px; display: flex; align-items: center; gap: 24px; flex-wrap: wrap;
    }}
    header .logo {{ height: 54px; width: auto; }}
    header .wordmark {{ font-size: 28px; font-weight: 700; }}
    header .title {{ flex: 1 1 320px; }}
    header h1 {{ margin: 0 0 4px; font-size: 22px; letter-spacing: 0.5px; }}
    header .meta {{ color: var(--grey); font-size: 13px; }}
    .verdict {{
      padding: 10px 18px; border-radius: 6px; color: #fff; font-family: {brand.HEADING_FONT};
      font-weight: 700; font-size: 15px; letter-spacing: 0.5px; white-space: nowrap;
    }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; margin-top: 16px; }}
    .card {{ background: var(--paper); border: 1px solid var(--track); border-radius: 8px; padding: 16px 20px; }}
    .card h2 {{ margin: 0 0 10px; font-size: 12px; letter-spacing: 1.5px; text-transform: uppercase; }}
    dl {{ margin: 0; display: grid; grid-template-columns: max-content 1fr; column-gap: 14px; row-gap: 3px; }}
    dt {{ color: var(--light); }}
    dd {{ margin: 0; }}
    .stats {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }}
    .stat {{ text-align: center; border-radius: 6px; padding: 10px 6px; background: var(--panel); border-top: 4px solid; }}
    .stat .n {{ font-size: 30px; font-weight: 700; line-height: 1.1; }}
    .stat .l {{ font-size: 12px; letter-spacing: 1px; text-transform: uppercase; }}
    .shots {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; margin-top: 16px; }}
    .shots figure {{ margin: 0; background: var(--paper); border: 1px solid var(--track); border-radius: 8px; padding: 10px; }}
    .shots img {{ width: 100%; height: auto; display: block; border-radius: 4px; }}
    .shots figcaption {{ padding: 8px 4px 2px; font-size: 13px; }}
    .legend {{ display: flex; gap: 18px; flex-wrap: wrap; margin-top: 10px; font-size: 13px; }}
    .dot {{ display: inline-block; width: 11px; height: 11px; border-radius: 50%; margin-right: 8px; vertical-align: -1px; }}
    section.rule {{ background: var(--paper); border: 1px solid var(--track); border-radius: 8px; padding: 14px 20px; margin-top: 14px; }}
    section.rule h3 {{ margin: 0; font-size: 16px; display: flex; align-items: center; gap: 10px; }}
    section.rule h3 .id {{ color: var(--blue); font-weight: 700; min-width: 28px; }}
    section.rule h3 .state {{ margin-left: auto; font-size: 12px; font-weight: 700; letter-spacing: 1px; text-transform: uppercase; }}
    section.rule .summary {{ margin: 8px 0 0; }}
    section.rule .short {{ margin: 2px 0 0; font-size: 12.5px; color: var(--light); }}
    ul.findings {{ list-style: none; margin: 10px 0 0; padding: 0; border-top: 1px solid var(--track); }}
    ul.findings li {{ padding: 8px 0; border-bottom: 1px solid var(--track); display: grid; grid-template-columns: 20px 1fr; }}
    ul.findings .t {{ color: var(--navy); font-weight: 600; }}
    ul.findings .d {{ grid-column: 2; font-size: 13px; }}
    ul.findings li.none {{ color: var(--light); }}
    footer {{ margin-top: 28px; font-size: 12px; color: var(--light); text-align: center; }}
    @media print {{
      body {{ background: #fff; }}
      .page {{ max-width: none; padding: 0; }}
      section.rule, .card, .shots figure {{ break-inside: avoid; }}
    }}
    
table.lengths {{ border-collapse: collapse; font-size: 13px; width: 100%; }}
table.lengths td {{ padding: 3px 4px; border-bottom: 1px solid #E9EEF6; }}
"""


def _verdict(results: dict[str, RuleResult]) -> tuple[str, str]:
    worst = max((r.worst for r in results.values()), default=Severity.OK)
    if worst == Severity.FAIL:
        return "Needs changes before printing", brand.FAIL
    if worst == Severity.WARN:
        return "Printable with care", brand.WARN
    return "Ready to print", brand.OK


def build_report(model: LoadedModel, profile: PrinterProfile, results: dict[str, RuleResult],
                 rules: list[Rule], screenshots: list[Screenshot] | None = None,
                 coloured_by: str = "", preview: PreviewInfo | None = None, view3d=None) -> str:
    """Return the complete HTML document as a string. `view3d` (report3d.View3D) embeds the model itself, to turn
    in the browser, with the original beside it when Scan and Fix has changed the part."""
    from layerwise import report3d
    screenshots = screenshots or []
    rule_by_id = {r.id: r for r in rules}
    x, y, z = (float(v) for v in model.size)
    now = datetime.now()
    fails = sum(1 for r in results.values() if r.worst == Severity.FAIL)
    warns = sum(1 for r in results.values() if r.worst == Severity.WARN)
    clean = sum(1 for r in results.values() if r.worst == Severity.OK)
    verdict, verdict_colour = _verdict(results)
    src = "STEP (B-rep)" if model.kind == "brep" else model.path.suffix.upper().lstrip(".")
    coloured_title = coloured_label(coloured_by, rules)

    parts: list[str] = []
    parts.append(f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(model.name)} - {_e(APP_NAME)} report</title>
<style>{_css()}{report3d.CSS if view3d is not None else ""}</style>
</head>
<body>
<div class="page">
<header>
  {_logo_tag()}
  <div class="title">
    <h1>DfAM report: {_e(model.name)}</h1>
    <div class="meta">{_e(APP_NAME)} {_e(__version__)} &nbsp;|&nbsp; {now.strftime('%d/%m/%Y %H:%M')} &nbsp;|&nbsp; CDG 3D TECH</div>
  </div>
  <div class="verdict" style="background:{verdict_colour}">{_e(verdict)}</div>
</header>
""")

    # ---- model, profile, readiness
    notes = "".join(f"<li>{_e(n)}</li>" for n in model.load_notes)
    notes_html = f'<ul style="margin:8px 0 0;padding-left:18px;font-size:13px">{notes}</ul>' if notes else ""
    parts.append(f"""
<div class="grid">
  <div class="card">
    <h2>Model</h2>
    <dl>
      <dt>File</dt><dd>{_e(model.name)}</dd>
      <dt>Folder</dt><dd style="word-break:break-all">{_e(model.path.parent)}</dd>
      <dt>Format</dt><dd>{_e(src)}</dd>
      <dt>Size</dt><dd>{x:.1f} x {y:.1f} x {z:.1f} mm</dd>
      <dt>Triangles</dt><dd>{model.triangle_count:,}</dd>
      <dt>Mesh</dt><dd>{"watertight" if model.mesh.is_watertight else "NOT watertight"}</dd>
    </dl>{notes_html}
  </div>
  <div class="card">
    <h2>Printer profile</h2>
    <dl>
      <dt>Nozzle</dt><dd>{profile.nozzle_mm:g} mm</dd>
      <dt>Layer height</dt><dd>{profile.layer_height_mm:g} mm</dd>
      <dt>Line width</dt><dd>{profile.line_width_mm:.2f} mm</dd>
    </dl>
  </div>
  <div class="card">
    <h2>Readiness</h2>
    <div class="stats">
      <div class="stat" style="border-color:{brand.FAIL}"><div class="n">{fails}</div><div class="l">Failing</div></div>
      <div class="stat" style="border-color:{brand.WARN}"><div class="n">{warns}</div><div class="l">Struggling</div></div>
      <div class="stat" style="border-color:{brand.OK}"><div class="n">{clean}</div><div class="l">Clean</div></div>
    </div>
    <p style="margin:10px 0 0;font-size:13px">{len(results)} of {len(rules)} checks run.</p>
  </div>
</div>
""")

    # ---- screenshots
    if screenshots:
        figs = "".join(
            f'<figure><img src="data:image/png;base64,{_b64(s.png)}" alt="{_e(s.caption)}">'
            f'<figcaption>{_e(s.caption)}</figcaption></figure>' for s in screenshots)
        legend = "".join(f'<span>{_dot(sev)}{SEVERITY_LABEL[sev]}</span>'
                         for sev in (Severity.OK, Severity.WARN, Severity.FAIL, Severity.NEUTRAL))
        by = f" coloured by <b>{_e(coloured_title)}</b>" if coloured_title else ""
        parts.append(f"""
<div class="card" style="margin-top:16px">
  <h2>Views</h2>
  <div style="font-size:13px">The model{by}.</div>
  <div class="shots">{figs}</div>
  <div class="legend">{legend}</div>
</div>
""")

    # ---- the model itself, to turn and zoom (and, after Scan and Fix, the original against the fixed model)
    if view3d is not None:
        parts.append(report3d.section(view3d))

    # ---- one section per rule, in rule order
    parts.append('<h2 style="margin:26px 0 0;font-size:13px;letter-spacing:1.5px;text-transform:uppercase">The ten checks</h2>')
    for rule in rules:
        r = results.get(rule.id)
        if r is None:
            state = "Not run" if rule.implemented else "Not available"
            parts.append(f"""
<section class="rule">
  <h3><span class="id">{_e(rule.id)}</span>{_e(rule.title)}<span class="state" style="color:{L["LIGHT_GREY"]}">{state}</span></h3>
  <p class="short">{_e(rule.short)}</p>
</section>""")
            continue
        colour = SEVERITY_COLOUR[r.worst]
        if r.findings:
            items = "".join(
                f'<li>{_dot(f.severity)}<span class="t">{_e(f.title)}</span><span class="d">{_e(f.detail)}</span></li>'
                for f in r.findings)
        else:
            items = f'<li class="none">{_dot(Severity.OK)}<span>Nothing to report for this check.</span></li>'
        parts.append(f"""
<section class="rule">
  <h3><span class="id">{_e(rule.id)}</span>{_e(rule.title)}<span class="state" style="color:{colour}">{_dot(r.worst)}{SEVERITY_LABEL[r.worst]}</span></h3>
  <p class="short">{_e(rule.short)}</p>
  <p class="summary">{_e(r.summary)}</p>
  <ul class="findings">{items}</ul>
</section>""")

    # ---- print preview (OrcaSlicer toolpaths)
    if preview is not None:
        rows = "".join(f'<tr><td><span class="dot" style="background:{preview.colours.get(f, "#B2B2B2")}"></span>{_e(f)}</td>'
                       f'<td style="text-align:right">{_fmt_len(mm)}</td></tr>'
                       for f, mm in sorted(preview.lengths.items(), key=lambda kv: -kv[1]) if mm > 0)
        parts.append(f"""
<div class="card" style="margin-top:16px">
  <h2>Print preview</h2>
  <div style="font-size:13px">Sliced in {preview.seconds:.1f} s at {_e(preview.settings)},
  {profile.layer_height_mm:g} mm layers, {profile.nozzle_mm:g} mm nozzle: {preview.layers} layers, {preview.moves:,} moves.</div>
  <div class="shots" style="grid-template-columns: 2fr 1fr; align-items:start">
    <figure><img src="data:image/png;base64,{_b64(preview.png)}" alt="G-code preview"><figcaption>Toolpaths by feature</figcaption></figure>
    <table class="lengths">{rows}</table>
  </div>
</div>
""")

    parts.append(f"""
<footer>{_e(APP_NAME)} {_e(__version__)} &nbsp;|&nbsp; CDG 3D TECH &nbsp;|&nbsp; designed by Paul Sharman &nbsp;|&nbsp;
Generated {now.strftime('%d/%m/%Y %H:%M')}</footer>
</div>
</body>
</html>
""")
    return "".join(parts)


def _fmt_len(mm: float) -> str:
    return f"{mm / 1000:.1f} m" if mm >= 1000 else f"{mm:.0f} mm"


def write_report(path: str | Path, document: str) -> Path:
    path = Path(path)
    path.write_text(document, encoding="utf-8")
    return path


# ---- PDF ---------------------------------------------------------------------------------------
# Rendered by Qt itself: QTextDocument lays out a simple table-based HTML (the subset Qt's rich text
# supports: tables, images, inline colour and size) and QPdfWriter prints it. No extra dependency.

PDF_DPI = 96                     # so CSS-ish pixel widths below mean what they do on screen
PDF_MARGIN_MM = 12.0
PDF_CONTENT_W = int((210 - 2 * PDF_MARGIN_MM) / 25.4 * PDF_DPI)   # A4 portrait usable width, px


def _pdf_dot(sev: Severity) -> str:
    return f'<span style="color:{SEVERITY_COLOUR[sev]}; font-size:11pt">&#9679;</span>'


def _img_tag(name: str, png: bytes, width: int) -> str:
    """<img> sized from the PNG header so Qt keeps the aspect ratio."""
    import struct
    w, h = struct.unpack(">II", png[16:24]) if png[:8] == b"\x89PNG\r\n\x1a\n" else (4, 3)
    height = max(int(round(width * h / max(w, 1))), 1)
    return f'<img src="{name}" width="{width}" height="{height}">'


def build_pdf(path: str | Path, model: LoadedModel, profile: PrinterProfile, results: dict[str, RuleResult],
              rules: list[Rule], views: list[Screenshot], rule_views: dict[str, list[Screenshot]],
              coloured_by: str = "", preview: PreviewInfo | None = None) -> Path:
    from PySide6.QtCore import QMarginsF, QSizeF, QUrl
    from PySide6.QtGui import QFont, QImage, QPageLayout, QPageSize, QPdfWriter, QTextDocument

    path = Path(path)
    rule_by_id = {r.id: r for r in rules}
    x, y, z = (float(v) for v in model.size)
    now = datetime.now()
    fails = sum(1 for r in results.values() if r.worst == Severity.FAIL)
    warns = sum(1 for r in results.values() if r.worst == Severity.WARN)
    clean = sum(1 for r in results.values() if r.worst == Severity.OK)
    verdict, verdict_colour = _verdict(results)
    src = "STEP (B-rep)" if model.kind == "brep" else model.path.suffix.upper().lstrip(".")
    coloured_title = coloured_label(coloured_by, rules)

    doc = QTextDocument()
    doc.setDefaultFont(QFont("Segoe UI", 9))
    doc.setDocumentMargin(0)
    resources: dict[str, bytes] = {}

    def img(name: str, png: bytes, width: int) -> str:
        resources[name] = png
        return _img_tag(name, png, width)

    W = PDF_CONTENT_W
    navy, grey, light, track, panel = brand.NAVY, L["GREY"], L["LIGHT_GREY"], L["TRACK"], L["PANEL"]
    h2 = f'style="color:{navy}; font-size:10pt; font-weight:bold"'
    parts: list[str] = []

    # ---- page 1: header, details, pass/fail list with the isometric view
    logo_cell = ""
    if brand.LOGO_PATH.exists():
        logo_cell = img("logo", brand.LOGO_PATH.read_bytes(), 170)
    parts.append(f"""
<table width="100%" cellpadding="6" cellspacing="0" style="border-bottom: 3px solid {navy}">
<tr>
  <td width="185" valign="middle">{logo_cell}</td>
  <td valign="middle">
    <span style="color:{navy}; font-size:14pt; font-weight:bold">DfAM report: {_e(model.name)}</span><br>
    <span style="color:{grey}; font-size:8.5pt">{_e(APP_NAME)} {_e(__version__)} &nbsp;|&nbsp; {now.strftime('%d/%m/%Y %H:%M')} &nbsp;|&nbsp; CDG 3D TECH</span>
  </td>
  <td width="200" align="right" valign="middle">
    <table cellpadding="8" cellspacing="0"><tr><td bgcolor="{verdict_colour}" align="center">
      <span style="color:#ffffff; font-weight:bold; font-size:10pt">{_e(verdict)}</span></td></tr></table>
  </td>
</tr>
</table>
<p style="font-size:4pt">&nbsp;</p>
<table width="100%" cellpadding="6" cellspacing="6">
<tr valign="top">
  <td width="34%" bgcolor="{panel}">
    <span {h2}>MODEL</span><br>
    <span style="color:{light}">File</span> &nbsp;{_e(model.name)}<br>
    <span style="color:{light}">Format</span> &nbsp;{_e(src)}<br>
    <span style="color:{light}">Size</span> &nbsp;{x:.1f} x {y:.1f} x {z:.1f} mm<br>
    <span style="color:{light}">Triangles</span> &nbsp;{model.triangle_count:,}<br>
    <span style="color:{light}">Mesh</span> &nbsp;{"watertight" if model.mesh.is_watertight else "NOT watertight"}
  </td>
  <td width="33%" bgcolor="{panel}">
    <span {h2}>PRINTER PROFILE</span><br>
    <span style="color:{light}">Nozzle</span> &nbsp;{profile.nozzle_mm:g} mm<br>
    <span style="color:{light}">Layer height</span> &nbsp;{profile.layer_height_mm:g} mm<br>
    <span style="color:{light}">Line width</span> &nbsp;{profile.line_width_mm:.2f} mm<br>
  </td>
  <td width="33%" bgcolor="{panel}">
    <span {h2}>READINESS</span><br>
    <table width="100%" cellpadding="4" cellspacing="2"><tr>
      <td align="center" style="border-top: 3px solid {brand.FAIL}"><span style="font-size:18pt; font-weight:bold; color:{navy}">{fails}</span><br><span style="font-size:7.5pt">FAILING</span></td>
      <td align="center" style="border-top: 3px solid {brand.WARN}"><span style="font-size:18pt; font-weight:bold; color:{navy}">{warns}</span><br><span style="font-size:7.5pt">STRUGGLING</span></td>
      <td align="center" style="border-top: 3px solid {brand.OK}"><span style="font-size:18pt; font-weight:bold; color:{navy}">{clean}</span><br><span style="font-size:7.5pt">CLEAN</span></td>
    </tr></table>
    <span style="font-size:8pt">{len(results)} of {len(rules)} checks run.</span>
  </td>
</tr>
</table>
""")

    by_view = {s.view: s for s in views}
    rows = []
    for rule in rules:
        r = results.get(rule.id)
        if r is None:
            rows.append(f'<tr><td width="18" valign="top"><span style="color:{light}; font-size:11pt">&#9679;</span></td>'
                        f'<td valign="top"><b style="color:{navy}">{_e(rule.id)} {_e(rule.title)}</b><br>'
                        f'<span style="color:{light}; font-size:8pt">Not run</span></td></tr>')
            continue
        rows.append(f'<tr><td width="18" valign="top">{_pdf_dot(r.worst)}</td>'
                    f'<td valign="top"><b style="color:{navy}">{_e(rule.id)} {_e(rule.title)}</b> '
                    f'<span style="color:{SEVERITY_COLOUR[r.worst]}; font-size:8pt; font-weight:bold">{SEVERITY_LABEL[r.worst].upper()}</span><br>'
                    f'<span style="font-size:8pt">{_e(r.summary)}</span></td></tr>')
    iso = by_view.get("iso")
    iso_cell = img("view_iso", iso.png, 320) if iso else ""
    parts.append(f"""
<p style="font-size:4pt">&nbsp;</p>
<table width="100%" cellpadding="4" cellspacing="0">
<tr valign="top">
  <td width="{W - 345}"><span {h2}>WHAT PASSES AND WHAT FAILS</span>
    <table width="100%" cellpadding="3" cellspacing="0">{"".join(rows)}</table></td>
  <td width="335" align="center">{iso_cell}<br>
    <span style="font-size:8pt; color:{grey}">Isometric{(", coloured by " + ("all checks" if coloured_by == "all" else "rule " + _e(coloured_by))) if coloured_title else ""}</span></td>
</tr>
</table>
""")

    # ---- page 2: the six orthogonal views
    cells = []
    for key, label in (("top", "Top"), ("under", "Below"), ("front", "Front"), ("back", "Back"), ("left", "Left"), ("right", "Right")):
        s = by_view.get(key)
        if s is None:
            continue
        cells.append(f'<td align="center" width="33%">{img("view_" + key, s.png, 218)}<br>'
                     f'<span style="font-size:8pt; color:{grey}">{label}</span></td>')
    rows_html = "".join(f"<tr>{''.join(cells[i:i + 3])}</tr>" for i in range(0, len(cells), 3))
    legend = " &nbsp; ".join(f"{_pdf_dot(sev)} {SEVERITY_LABEL[sev]}" for sev in (Severity.OK, Severity.WARN, Severity.FAIL, Severity.NEUTRAL))
    parts.append(f"""
<p style="page-break-before: always; font-size:2pt">&nbsp;</p>
<span {h2}>VIEWS</span> <span style="font-size:8pt; color:{grey}">{("coloured by " + _e(coloured_title)) if coloured_title else ""}</span>
<table width="100%" cellpadding="4" cellspacing="4">{rows_html}</table>
<p style="font-size:8pt">{legend}</p>
""")

    # ---- rule sections (flow on from the views)
    parts.append(f'<p style="font-size:6pt">&nbsp;</p><span {h2}>THE TEN CHECKS</span>')
    for rule in rules:
        r = results.get(rule.id)
        if r is None:
            state = "Not run" if rule.implemented else "Not available"
            parts.append(f"""
<table width="100%" cellpadding="6" cellspacing="0" style="border-top: 1px solid {track}">
<tr><td><b style="color:{navy}; font-size:10pt">{_e(rule.id)} &nbsp;{_e(rule.title)}</b>
  <span style="color:{light}; font-size:8pt">&nbsp; {state}</span><br>
  <span style="color:{light}; font-size:8pt">{_e(rule.short)}</span></td></tr></table>""")
            continue
        items = "".join(
            f'<tr><td width="16" valign="top">{_pdf_dot(f.severity)}</td><td valign="top"><b style="color:{navy}">{_e(f.title)}</b><br>'
            f'<span style="font-size:8pt">{_e(f.detail)}</span></td></tr>' for f in r.findings) or \
            f'<tr><td width="16">{_pdf_dot(Severity.OK)}</td><td><span style="color:{light}">Nothing to report for this check.</span></td></tr>'
        pics = ""
        shots = rule_views.get(rule.id) or []
        if shots:
            pics = "<table cellpadding=\"2\" cellspacing=\"0\"><tr>" + "".join(
                f'<td align="center">{img(f"rule_{rule.id}_{s.view}", s.png, 165)}<br>'
                f'<span style="font-size:7pt; color:{grey}">{_e(s.caption.split(" coloured")[0])}</span></td>' for s in shots) + "</tr></table>"
        parts.append(f"""
<table width="100%" cellpadding="6" cellspacing="0" style="border-top: 1px solid {track}">
<tr valign="top">
  <td><b style="color:{navy}; font-size:10pt">{_e(rule.id)} &nbsp;{_e(rule.title)}</b>
    &nbsp; {_pdf_dot(r.worst)} <span style="color:{SEVERITY_COLOUR[r.worst]}; font-size:8pt; font-weight:bold">{SEVERITY_LABEL[r.worst].upper()}</span><br>
    <span style="color:{light}; font-size:8pt">{_e(rule.short)}</span><br>
    <span>{_e(r.summary)}</span>
    <table width="100%" cellpadding="3" cellspacing="0">{items}</table>
  </td>
  {"<td width='350'>" + pics + "</td>" if pics else ""}
</tr>
</table>""")

    if preview is not None:
        rows = "".join(f'<tr><td><span style="color:{preview.colours.get(f, "#B2B2B2")}">&#9632;</span> {_e(f)}</td>'
                       f'<td align="right">{_fmt_len(mm)}</td></tr>'
                       for f, mm in sorted(preview.lengths.items(), key=lambda kv: -kv[1]) if mm > 0)
        parts.append(f"""
<p style="font-size:4pt">&nbsp;</p>
<table width="100%" cellpadding="6" cellspacing="0" style="border-top: 2px solid {navy}"><tr><td>
<span {h2}>PRINT PREVIEW</span><br>
<span style="font-size:8.5pt">Sliced in {preview.seconds:.1f} s at {_e(preview.settings)},
{profile.layer_height_mm:g} mm layers, {profile.nozzle_mm:g} mm nozzle: {preview.layers} layers, {preview.moves:,} moves.</span>
</td></tr></table>
<table width="100%" cellpadding="4" cellspacing="0"><tr valign="top">
  <td width="62%">{img("preview", preview.png, int(W * 0.60))}</td>
  <td width="38%"><table cellpadding="3" cellspacing="0" style="font-size:8.5pt">{rows}</table></td>
</tr></table>
""")
    parts.append(f'<p style="font-size:7.5pt; color:{light}" align="center">{_e(APP_NAME)} {_e(__version__)} &nbsp;|&nbsp; CDG 3D TECH '
                 f'&nbsp;|&nbsp; designed by Paul Sharman &nbsp;|&nbsp; generated {now.strftime("%d/%m/%Y %H:%M")}</p>')

    for name, png in resources.items():
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), QImage.fromData(png))
    doc.setHtml("".join(parts))

    writer = QPdfWriter(str(path))
    writer.setTitle(f"{model.name} - {APP_NAME} report")
    writer.setCreator(f"{APP_NAME} {__version__}")
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(PDF_MARGIN_MM, PDF_MARGIN_MM, PDF_MARGIN_MM, PDF_MARGIN_MM), QPageLayout.Unit.Millimeter)
    writer.setResolution(PDF_DPI)
    # Paginate the document ourselves: otherwise QTextDocument.print adds its own 2 cm margins on top of the
    # writer's and squeezes everything into a narrow column.
    doc.setPageSize(QSizeF(writer.width(), writer.height()))
    doc.print_(writer)
    return path
