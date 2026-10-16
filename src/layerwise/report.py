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
from layerwise.model import LoadedModel
from layerwise.rules import PrinterProfile, Rule, RuleResult, Severity

SEVERITY_COLOUR = {
    Severity.OK: brand.OK,
    Severity.WARN: brand.WARN,
    Severity.FAIL: brand.FAIL,
    Severity.NEUTRAL: brand.LIGHT_GREY,
}
SEVERITY_LABEL = {Severity.OK: "OK", Severity.WARN: "Struggles", Severity.FAIL: "Fails", Severity.NEUTRAL: "n/a"}


@dataclass
class Screenshot:
    caption: str
    png: bytes


def default_path(model: LoadedModel) -> Path:
    """<model>_layerwise_report.html next to the model file."""
    return model.path.with_name(model.path.stem + "_layerwise_report.html")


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


def png_bytes(plotter) -> bytes:
    """Render the plotter and return the frame as PNG bytes (used for the embedded screenshots)."""
    from PIL import Image
    img = plotter.screenshot(return_img=True)
    buf = io.BytesIO()
    Image.fromarray(np.asarray(img)).save(buf, format="PNG", optimize=True)
    return buf.getvalue()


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
      --navy: {brand.NAVY}; --blue: {brand.BLUE}; --sky: {brand.SKY}; --grey: {brand.GREY};
      --light: {brand.LIGHT_GREY}; --track: {brand.TRACK}; --panel: {brand.PANEL}; --paper: {brand.PAPER};
      --ok: {brand.OK}; --warn: {brand.WARN}; --fail: {brand.FAIL}; --neutral: {brand.NEUTRAL};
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
                 coloured_by: str = "") -> str:
    """Return the complete HTML document as a string."""
    screenshots = screenshots or []
    rule_by_id = {r.id: r for r in rules}
    x, y, z = (float(v) for v in model.size)
    now = datetime.now()
    fails = sum(1 for r in results.values() if r.worst == Severity.FAIL)
    warns = sum(1 for r in results.values() if r.worst == Severity.WARN)
    clean = sum(1 for r in results.values() if r.worst == Severity.OK)
    verdict, verdict_colour = _verdict(results)
    src = "STEP (B-rep)" if model.kind == "brep" else model.path.suffix.upper().lstrip(".")
    coloured_title = ""
    if coloured_by and coloured_by in rule_by_id:
        coloured_title = f"{coloured_by} {rule_by_id[coloured_by].title}"

    parts: list[str] = []
    parts.append(f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(model.name)} - {_e(APP_NAME)} report</title>
<style>{_css()}</style>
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
      <dt>Printer</dt><dd>{_e(profile.name)}</dd>
      <dt>Nozzle</dt><dd>{profile.nozzle_mm:g} mm</dd>
      <dt>Layer height</dt><dd>{profile.layer_height_mm:g} mm</dd>
      <dt>Line width</dt><dd>{profile.line_width_mm:.2f} mm</dd>
      <dt>Bed</dt><dd>{profile.bed_x_mm:g} x {profile.bed_y_mm:g} x {profile.bed_z_mm:g} mm</dd>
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

    # ---- one section per rule, in rule order
    parts.append('<h2 style="margin:26px 0 0;font-size:13px;letter-spacing:1.5px;text-transform:uppercase">The ten checks</h2>')
    for rule in rules:
        r = results.get(rule.id)
        if r is None:
            state = "Not run" if rule.implemented else "Not available"
            parts.append(f"""
<section class="rule">
  <h3><span class="id">{_e(rule.id)}</span>{_e(rule.title)}<span class="state" style="color:{brand.LIGHT_GREY}">{state}</span></h3>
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

    parts.append(f"""
<footer>{_e(APP_NAME)} {_e(__version__)} &nbsp;|&nbsp; CDG 3D TECH &nbsp;|&nbsp; designed by Paul Sharman &nbsp;|&nbsp;
Generated {now.strftime('%d/%m/%Y %H:%M')}</footer>
</div>
</body>
</html>
""")
    return "".join(parts)


def write_report(path: str | Path, document: str) -> Path:
    path = Path(path)
    path.write_text(document, encoding="utf-8")
    return path
