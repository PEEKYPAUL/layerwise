"""The README's pictures, taken from the real window driving the generated test parts.

Opens LayerWise from source, loads the sample bracket and the parts of tests/models, puts each feature up the way a
user would, and grabs it into docs/screenshots. Only generated parts are used: a customer's part never goes in here.
The window runs on settings of its own, so the theme and the last folder of the installed copy are left alone.

Run:  python tests/models/make_test_models.py        (once, the parts are not in the repo)
      python tools/make_screenshots.py [name ...]    (all of them, or only the ones named; --list prints the names)
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = ROOT / "docs" / "screenshots"
MODELS = ROOT / "tests" / "models"
BRACKET = ROOT / "assets" / "tutorial" / "bracket.step"
WIDTH = 1200                                         # pixels across in the repo; a README column never needs more

SHOTS: dict[str, object] = {}


def shot(name: str):
    def deco(fn):
        SHOTS[name] = fn
        return fn
    return deco


class Stage:
    """The window, and the few things every picture needs: load, settle, grab."""

    def __init__(self) -> None:
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        from layerwise import brand
        self.app = QApplication.instance() or QApplication(sys.argv[:1])
        self.app.setStyle("Fusion")
        brand.set_theme("light")
        self.app.setStyleSheet(brand.STYLESHEET)
        from layerwise.ui.main_window import MainWindow
        self.win = MainWindow()
        self.tmp = Path(tempfile.mkdtemp(prefix="layerwise_shots_"))
        self.win.settings = QSettings(str(self.tmp / "settings.ini"), QSettings.Format.IniFormat)
        self.win.resize(1500, 950)
        self.win.show()
        self.vp, self.panel = self.win.viewport, self.win.panel
        self.settle(1.0)

    def settle(self, seconds: float = 0.4) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)

    def until(self, ok, seconds: float, what: str) -> None:
        end = time.monotonic() + seconds
        while not ok():
            if time.monotonic() > end:
                raise TimeoutError(what)
            self.app.processEvents()
            time.sleep(0.02)

    def load(self, path: Path, rule: str = "all") -> None:
        if self.win.wizard is not None and self.win.wizard.active:
            self.win.wizard.stop()
        self.win.compare(False)
        self.win.exit_preview()
        self.win.open_path(path, checks="now")
        self.win.run_simulation()
        self.colour(rule)
        self.vp.reset_camera()

    def colour(self, rule: str) -> None:
        cmb = self.panel.cmb_active
        i = cmb.findData(rule)
        if i < 0:
            raise KeyError(f"no check {rule} in the colour box")
        cmb.setCurrentIndex(i)

    def look(self, direction) -> None:
        self.vp.view_direction(direction)

    def grab(self, name: str, view_only: bool = False) -> None:
        self.settle(0.9)                             # the camera's glide, the card's fit
        self.vp.plotter.render()
        self.settle(0.2)
        pm = (self.vp if view_only else self.win).grab()
        raw = self.tmp / f"{name}.png"
        pm.save(str(raw))
        save(raw, name)

    def wizard(self, part: str, kind: str, option: str) -> None:
        """Scan and Fix on the first finding of this kind that the option builds on, its preview up."""
        from layerwise.fix import options_for
        self.load(BRACKET if part == "bracket" else MODELS / f"dfam_test_{part}.step")
        self.win.scan_and_fix()
        w = self.win.wizard
        for i, t in enumerate(list(w.queue)):
            if t.kind != kind or option not in {o.id for o in options_for(t, w.profile)}:
                continue
            w.index = i
            w._choice[kind] = option
            w._show_current()
            opt = w._opt(option)
            if w._candidate(t, opt, w.card.params() or opt.defaults()).ok:
                return
        raise LookupError(f"{part}: no {kind} that '{option}' builds on; queue = {[t.kind for t in w.queue]}")


def save(raw: Path, name: str) -> None:
    """Into docs/screenshots as WebP, no wider than WIDTH: the colours carry the meaning here, and a 256 colour
    PNG turned the red and green dots brown."""
    from PIL import Image
    im = Image.open(raw).convert("RGB")
    if im.width > WIDTH:
        im = im.resize((WIDTH, round(im.height * WIDTH / im.width)), Image.LANCZOS)
    OUT.mkdir(parents=True, exist_ok=True)
    im.save(OUT / f"{name}.webp", quality=90, method=6)


# ---- the window and the checks ------------------------------------------------------------------------------
@shot("overview")
def _(s: Stage) -> None:
    s.load(BRACKET)
    s.look((1.0, 0.75, -0.45))
    s.grab("overview")


@shot("theme-dark")
def _(s: Stage) -> None:
    s.load(BRACKET)
    s.look((1.0, 0.75, -0.45))
    s.win.set_theme("dark")
    try:
        s.grab("theme-dark")
    finally:
        s.win.set_theme("light")


UNDER, ISO = (1.0, -1.0, -0.7), (1.0, -1.0, 0.8)
CHECKS = {"01": ("boss.step", (1.0, 0.9, -0.35)), "02": ("bridge.stl", UNDER), "03": ("fillet.step", UNDER),
          "04": ("bracket.stl", ISO), "05": ("draft_complex.step", ISO), "06": ("holes.step", (0.5, -1.0, 0.45)),
          "07": ("holes.step", (0.15, -0.35, -1.0)), "08": ("everything.stl", UNDER), "10": ("thin.stl", ISO)}
PICKED = ("02", "04", "05", "08", "10")              # with the worst finding picked; on a curved face the outline hides it


def _check(rid: str, part: str, direction):
    def run(s: Stage) -> None:
        s.load(MODELS / f"dfam_test_{part}", rid)
        if rid == "10":
            s.panel._rule_boxes["10"].setChecked(True)
            s.settle(0.8)
            s.colour("10")
        s.look(direction)
        if rid in PICKED and s.panel.lst.count():
            s.panel.lst.setCurrentRow(0)
            s.settle(0.8)
            s.look(direction)
        s.grab(f"check-{rid}")
        if rid == "10":
            s.panel._rule_boxes["10"].setChecked(False)
    return run


for _rid, (_part, _dir) in CHECKS.items():
    SHOTS[f"check-{_rid}"] = _check(_rid, _part, _dir)


@shot("check-09")
def _(s: Stage) -> None:
    s.load(MODELS / "dfam_test_everything.stl", "09")
    if s.panel.lst.count() > 1:
        s.panel.lst.setCurrentRow(1)
    s.grab("check-09")


@shot("hover-tip")
def _(s: Stage) -> None:
    s.load(BRACKET)
    s.look((1.0, 0.75, -0.45))
    s.settle(0.5)
    vp = s.vp
    inter = vp.plotter.interactor
    ratio = float(inter.devicePixelRatioF() or 1.0)
    vp._tip_picker.InitializePickList()
    vp._tip_picker.AddPickList(vp._model_actor)
    best = None
    for qy in range(int(inter.height() * 0.2), int(inter.height() * 0.75), 12):
        for qx in range(int(inter.width() * 0.2), int(inter.width() * 0.7), 12):
            hit = vp._tip_picker.Pick(qx * ratio, (inter.height() - qy) * ratio, 0, vp.plotter.renderer)
            face = vp._tip_picker.GetCellId() if hit else -1
            entries = vp._tip_entries(int(face)) if face >= 0 else []
            if entries and (best is None or qx > best[0]):
                best = (qx, qy, entries)
    if best is None:
        raise LookupError("nothing flagged under the cursor")
    vp._tip.set_entries(best[2])
    vp._tip.place(best[0], best[1])
    vp._tip.show()
    s.grab("hover-tip", view_only=True)
    vp._hide_tip()


# ---- turning the part ---------------------------------------------------------------------------------------
@shot("rotate-rings")
def _(s: Stage) -> None:
    s.load(BRACKET)
    s.panel.set_mode("rotate")
    s.win._on_mode("rotate")
    s.grab("rotate-rings", view_only=True)
    s.panel.set_mode("")
    s.win._on_mode("")


@shot("lay-on-face")
def _(s: Stage) -> None:
    s.load(BRACKET)
    s.panel.set_mode("lay")
    s.win._on_mode("lay")
    s.grab("lay-on-face", view_only=True)
    s.panel.set_mode("")
    s.win._on_mode("")


@shot("auto-orient")
def _(s: Stage) -> None:
    s.load(BRACKET)
    s.win._auto_orient()
    s.vp.reset_camera()
    s.grab("auto-orient", view_only=True)


# ---- Scan and Fix: one before and after per kind of fix -------------------------------------------------------
# part, kind of finding, option, where to look from, and how much closer than the whole part
FIXES = {
    "fix-hole-teardrop": ("holes", "horizontal hole", "teardrop", (0.25, -1.0, 0.25), 1.5),
    "fix-slot-teardrop": ("slot", "horizontal slot", "teardrop", (0.3, -1.0, 0.2), 2.0),
    "fix-counterbore-steps": ("holes", "floating hole", "steps", (0.15, -0.35, -1.0), 2.2),
    "fix-boss-square": ("boss", "round boss on its side", "square", (1.0, 0.9, -0.35), 1.6),
    "fix-flared-lip": ("bellmouth", "flared lip", "fill", (1.0, -1.0, -0.5), 1.2),
    "fix-lip-chamfer": ("lip", "lip", "chamfer_under", (1.0, -0.8, -0.5), 1.2),
    "fix-bridge-corners": ("window", "bridge", "corners", (0.35, -1.0, -0.15), 1.2),
    "fix-off-plate": ("offplate", "off the plate", "fill", (0.5, -1.0, -0.35), 1.2),
    "fix-wedge": ("shelf", "cantilever", "wedge", (0.8, -1.0, -0.5), 1.3),
    "fix-join": ("shelf_twin", "cantilever", "join", (0.8, -1.0, -0.3), 1.6),
    "fix-support": ("shelf_twin", "cantilever", "support", (0.8, -1.0, -0.3), 1.6),
    "fix-fillet-chamfer": ("fillet", "fillet under an overhang", "chamfer", (1.0, -1.0, -0.5), 1.2),
    "fix-draft": ("draft_complex", "drafted wall", "bottom", ISO, 1.2),
}


def _pair(s: Stage, name: str, before: Path, after: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont
    tiles = []
    for path, word in ((before, "Before"), (after, "After")):
        im = Image.open(path).convert("RGB")
        w = min(im.width, round(im.height * 1.05))
        im = im.crop(((im.width - w) // 2, 0, (im.width + w) // 2, im.height)).resize((594, round(594 * im.height / w)),
                                                                                      Image.LANCZOS)
        d = ImageDraw.Draw(im)
        font = ImageFont.truetype("segoeuib.ttf", 26)
        d.rounded_rectangle((14, 14, 34 + d.textlength(word, font=font), 56), 6, fill="#1B2A6B")
        d.text((24, 17), word, font=font, fill="white")
        tiles.append(im)
    both = Image.new("RGB", (1200, tiles[0].height), "white")
    both.paste(tiles[0], (0, 0))
    both.paste(tiles[1], (606, 0))
    raw = s.tmp / f"{name}.png"
    both.save(raw)
    save(raw, name)


def _fix(name: str, part: str, kind: str, option: str, direction, zoom: float):
    def run(s: Stage) -> None:
        s.wizard(part, kind, option)
        w = s.win.wizard
        t = w._current()
        rule, at = t.rule_id, [float(v) for v in t.finding.centroid]
        before, after = s.tmp / f"{name}_before.png", s.tmp / f"{name}_after.png"

        def picture(path: Path) -> None:
            s.colour(rule)
            s.vp.clear_highlight()
            s.settle(0.3)
            s.vp._fly_timer.stop()                   # the wizard was on its way to the next finding
            s.look(direction)
            cam = s.vp.plotter.camera
            away = [p - f for p, f in zip(cam.position, cam.focal_point)]
            cam.focal_point = at
            cam.position = [a + d / zoom for a, d in zip(at, away)]
            s.vp.plotter.renderer.ResetCameraClippingRange()
            s.settle(0.3)
            s.vp.plotter.render()
            s.vp.plotter.screenshot(str(path))

        w.apply_all()                                # the fix on every finding like it, then the part as it was opened, from the same place
        s.win._stop_wizard()
        s.vp.gizmos_visible(False)
        try:
            s.colour("all")
            picture(after)
            s.win.open_path(s.win.model.path, checks="now")
            s.colour("all")
            picture(before)
        finally:
            s.vp.gizmos_visible(True)
        _pair(s, name, before, after)
    return run


for _name, _args in FIXES.items():
    SHOTS[_name] = _fix(_name, *_args)


@shot("scan-and-fix")
def _(s: Stage) -> None:
    s.wizard("window", "bridge", "corners")
    s.grab("scan-and-fix")
    s.win.wizard.stop()


def _fixed_bracket(s: Stage) -> None:
    """The sample part with everything the wizard can do applied, as the tour's "Do it for me" does."""
    s.load(BRACKET)
    s.win.scan_and_fix()
    w = s.win.wizard
    for _i in range(40):
        if not w.queue:
            break
        w.apply_all()
        s.settle(0.1)
    w.stop()
    s.vp.reset_camera()


@shot("compare")
def _(s: Stage) -> None:
    """compare-overlay, compare-side, gcode, report and schematic all start from the fixed bracket."""
    _fixed_bracket(s)
    s.win.compare(True, "fixed", "overlay")
    s.vp.reset_camera()
    s.grab("compare-overlay", view_only=True)
    s.win.compare(True, "fixed", "side")
    s.vp.reset_camera()
    s.grab("compare-side", view_only=True)
    s.win.compare(False)

    s.win.preview_gcode()
    s.until(lambda: s.vp.previewing, 120, "the slicing engine")
    s.vp.reset_camera()
    sl = s.vp.layer_slider.slider
    sl.setValue(int(sl.maximum() * 0.55))
    s.grab("gcode-viewer")
    s.win.exit_preview()

    from PySide6.QtGui import QDesktopServices       # the exports open what they wrote: not while taking pictures
    opened = QDesktopServices.openUrl
    QDesktopServices.openUrl = staticmethod(lambda *_a: True)
    try:
        html, pdf, sheet = s.tmp / "report.html", s.tmp / "report.pdf", s.tmp / "schematic.pdf"
        s.win.export_report(html)
        s.win.export_pdf(pdf)
        s.win.export_schematic(sheet)
    finally:
        QDesktopServices.openUrl = opened
    _pdf_page(s, pdf, "report-pdf")
    _pdf_page(s, sheet, "schematic")
    _html(s, html, "report-html")


def _pdf_page(s: Stage, path: Path, name: str, page: int = 0) -> None:
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtPdf import QPdfDocument
    doc = QPdfDocument()
    doc.load(str(path))
    size = doc.pagePointSize(page)
    im = doc.render(page, QSize(1600, round(1600 * size.height() / size.width())))
    flat = QImage(im.size(), QImage.Format.Format_RGB32)
    flat.fill(QColor("white"))
    p = QPainter(flat)
    p.drawImage(0, 0, im)
    p.end()
    raw = s.tmp / f"{name}.png"
    flat.save(str(raw))
    save(raw, name)


def _html(s: Stage, path: Path, name: str) -> None:
    """The report as a browser shows it, its 3D view running: Edge without a window, on a profile of its own."""
    for base in (r"C:\Program Files (x86)\Microsoft\Edge\Application", r"C:\Program Files\Microsoft\Edge\Application"):
        edge = Path(base) / "msedge.exe"
        if edge.exists():
            break
    else:
        print("  report-html skipped: Edge is not where it usually is")
        return
    raw = s.tmp / f"{name}.png"
    subprocess.run([str(edge), "--headless=new", "--enable-unsafe-swiftshader", "--hide-scrollbars",
                    f"--user-data-dir={s.tmp / 'edge'}", "--window-size=1200,1900", "--virtual-time-budget=6000",
                    f"--screenshot={raw}", path.as_uri()], capture_output=True, timeout=120)
    s.until(lambda: raw.exists() and raw.stat().st_size > 0, 60, "Edge's picture of the report")   # msedge.exe returns
    s.settle(1.5)                                                                                # before it is written
    save(raw, name)


@shot("schematic-picker")
def _(s: Stage) -> None:
    """The picker as the menu brings it up. It is a modal box, so the picture is taken from a timer inside it."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    s.load(BRACKET)
    took = []

    def snap() -> None:
        box = QApplication.activeModalWidget()
        if box is None:                              # not up yet: look again
            QTimer.singleShot(300, snap)
            return
        raw = s.tmp / "schematic-picker.png"
        box.grab().save(str(raw))
        save(raw, "schematic-picker")
        took.append(raw)
        box.reject()

    QTimer.singleShot(1500, snap)
    s.win.export_schematic()
    if not took:
        raise RuntimeError("the picker never came up")


@shot("tutorial")
def _(s: Stage) -> None:
    s.load(BRACKET)
    s.win.start_tutorial("window")
    s.settle(0.6)
    for _i in range(3):                              # on to "The ten DfAM checks"
        s.win.tour.next()
        s.settle(0.5)
    s.grab("tutorial")
    s.win.tour.finish(False)


def main() -> int:
    names = [a for a in sys.argv[1:] if not a.startswith("-")]
    if "--list" in sys.argv:
        print("\n".join(SHOTS))
        return 0
    unknown = [n for n in names if n not in SHOTS]
    if unknown:
        print(f"no such picture: {', '.join(unknown)}")
        return 2
    s = Stage()
    bad = []
    for name in names or list(SHOTS):
        t0 = time.monotonic()
        try:
            SHOTS[name](s)
            print(f"{name:24s} {time.monotonic() - t0:5.1f} s", flush=True)
        except Exception as exc:
            bad.append(name)
            print(f"{name:24s} FAILED: {exc}", flush=True)
            traceback.print_exc()
    s.win.shutdown_fix_engine()
    s.win.close()
    return 1 if bad else 0


if __name__ == "__main__":                           # the fix engine's worker process re-imports this file
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
