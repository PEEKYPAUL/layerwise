"""Check of where the schematics sheet puts its dimensions (dimlayout.py and schematic.arrange).

Every STEP test part and sample part is laid out at each of the four levels, at the suggested mix, and from the
opposite datum corner. On every one: no two figures or notes overlap, no leader crosses another, every figure the
plan asked for is on the sheet, nothing leaves its cell, the scale is an ordinary drawing scale, and TOP, FRONT
and RIGHT stay in line. Then the small parts of it on their own, a plate with 64 holes, and the PDF itself.

This one needs real fonts to measure text, so it runs on the ordinary Qt platform, not the offscreen one.

Run:  python tests/models/make_test_models.py   (once)      python tests/check_layout.py
"""
from __future__ import annotations

import io
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from layerwise import dimensions as dm, dimlayout, drawing, samples, schematic   # noqa: E402
from layerwise.model import load_model                                           # noqa: E402
from layerwise.rules import ALL_RULES, PrinterProfile                            # noqa: E402

MODELS = ROOT / "tests" / "models"
FAILED: list[str] = []


def check(what: str, ok: bool, detail: str = "") -> None:
    if not ok:
        FAILED.append(what)
    print(f"  {'ok  ' if ok else 'FAIL'} {what}{'  ' + detail if detail and not ok else ''}")


def laid_out(model, d, levels: dict[str, str], datum: str, measure, standard: str | None = None) -> list[str]:
    """Everything wrong with one sheet, as short strings (none = good). With a `standard` the callouts are written
    its way and the views laid out in its projection (first angle for "iso")."""
    wrong: list[str] = []
    first = standard == "iso"
    dims = dm.plan(model, d, levels, datum, standard)
    scale, laid, split = schematic.arrange(d, dims, measure, first)
    cells = schematic._cells(*split, first)[0]
    if not any(abs(scale - s) < 1e-9 for s in schematic.SCALES):
        wrong.append(f"scale {scale:.4f} is not an ordinary one")
    for key, (left, top, placed) in laid.items():
        view = d.views[key]
        for a, b in dimlayout.clashes(placed):
            wrong.append(f"{key}: '{a}' on '{b}'")
        if dimlayout.crossings(placed):
            wrong.append(f"{key}: {dimlayout.crossings(placed)} leaders cross")
        drawn = [t.s for t in placed.texts]
        for x in dims[key].linear:
            if dm.num(round(x.value, dims[key].decimals)) not in drawn:
                wrong.append(f"{key}: the figure {dm.num(x.value)} is missing")
        for n in dims[key].notes:
            if not all(part.rstrip(",") in " ".join(drawn) for part in dimlayout._BREAKS.split(n.text)):   # wherever it was broken
                wrong.append(f"{key}: the note {n.text} is missing")
        cx, cy, cw, ch = cells[key]
        x0, y0 = left - placed.left, top - placed.top
        x1, y1 = left + view.width * scale + placed.right, top + view.height * scale + placed.bottom
        if x0 < cx - 0.01 or y0 < cy + schematic.PAD - 0.01 or x1 > cx + cw + 0.01 or y1 > cy + ch + 0.01:
            wrong.append(f"{key}: leaves its cell ({x0 - cx:.1f}, {y0 - cy:.1f}, {cx + cw - x1:.1f}, {cy + ch - y1:.1f} mm to spare)")
    if abs(laid["top"][0] - laid["front"][0]) > 1e-6 or abs(laid["front"][1] - laid["right"][1]) > 1e-6:
        wrong.append("the views are out of line")
    under, beside = laid["top"][1] > laid["front"][1], laid["right"][0] < laid["front"][0]
    if under != first or beside != first:            # first angle: TOP under FRONT, RIGHT on its left
        wrong.append("the views are on the wrong sides of FRONT for the projection")
    return wrong


def main() -> int:
    parts = sorted(MODELS.glob("*.step"))
    if not parts:
        print("The test parts are missing. Make them first: python tests/models/make_test_models.py")
        return 1
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    canvas = QImage(64, 64, QImage.Format.Format_ARGB32)
    painter = QPainter(canvas)
    sheet = schematic._Sheet(painter, 300 / 25.4)
    measure = sheet.measure
    check("text is measured with a real font", 4.0 < measure("Ø10 THRU") < 20.0 and measure("0") < measure("00"), f"{measure('Ø10 THRU'):.2f} mm")

    print("the small parts")
    over = dimlayout.Placed(texts=[dimlayout.Text(0, 0, 5, 2, "a"), dimlayout.Text(3, 1, 5, 2, "b"), dimlayout.Text(20, 0, 5, 2, "c")],
                            leaders=[(0, 0, 10, -10), (10, 0, 0, -10), (20, 0, 30, -10)])
    check("the test for overlapping figures and crossing leaders finds them when they are there",
          dimlayout.clashes(over) == [("a", "b")] and dimlayout.crossings(over) == 1)
    check("labels far apart stay where they are", dimlayout.spread([0.0, 10.0, 30.0], 3.3) == [0.0, 10.0, 30.0])
    got = dimlayout.spread([10.0, 10.5, 11.0], 3.3)
    check("labels too close move apart as one block, centred on where they wanted to be",
          abs(got[1] - got[0] - 3.3) < 1e-9 and abs(got[2] - got[1] - 3.3) < 1e-9 and abs(sum(got) / 3 - 10.5) < 1e-9, str(got))
    got = dimlayout.spread([5.0, 1.0, 1.2], 3.3)
    check("and keep the order of what they measure, whatever order they came in", got[1] < got[2] < got[0], str(got))
    lines = dimlayout.wrap("Ø108, Ø85.2, Ø60 THRU, C'BORE Ø82.2 x 18", measure)
    check("a long note is broken at its commas", len(lines) >= 2 and all(measure(s) <= dimlayout.WRAP for s in lines)
          and " ".join(lines) == "Ø108, Ø85.2, Ø60 THRU, C'BORE Ø82.2 x 18", str(lines))
    check("a short one is left alone", dimlayout.wrap("Ø8 THRU", measure) == ["Ø8 THRU"])
    lines = dimlayout.wrap("Ø108, Ø85.2, Ø60 THRU \u2334 Ø82.2 \u21a7 18", measure)
    check("and one written with symbols may also be broken before its counterbore", len(lines) >= 2 and lines[-1].startswith("\u2334")
          and all(measure(s) <= dimlayout.WRAP for s in lines) and " ".join(lines) == "Ø108, Ø85.2, Ø60 THRU \u2334 Ø82.2 \u21a7 18", str(lines))
    check("the counterbore and depth symbols have glyphs (they are measured wider than nothing)",
          measure("\u2334") > 0.5 and measure("\u21a7") > 0.5, f"{measure(chr(0x2334)):.2f} and {measure(chr(0x21a7)):.2f} mm")
    check("the scale goes down to an ordinary one", schematic.nice_scale(0.9) == 1 / 1.5 and schematic.nice_scale(1.0) == 1.0
          and schematic.scale_text(1 / 1.5) == "SCALE 1:1.5" and schematic.scale_text(2.0) == "SCALE 2:1")

    print("every part, every level")
    sheets = 0
    for path in [*samples.sample_paths(), *parts, *sorted(MODELS.glob("*.stl"))]:
        model = load_model(path)
        d = drawing.make(model)
        wrong: list[str] = []
        for level in dm.LEVELS:
            wrong += [f"[{level}] {w}" for w in laid_out(model, d, {k: level for k in dm.VIEW_KEYS}, "bl", measure)]
            sheets += 1
        wrong += [f"[suggested] {w}" for w in laid_out(model, d, dm.suggest(model, d), "bl", measure)]
        wrong += [f"[complete, top right] {w}" for w in laid_out(model, d, {k: "complete" for k in dm.VIEW_KEYS}, "tr", measure)]
        wrong += [f"[standard, bottom right] {w}" for w in laid_out(model, d, {k: "standard" for k in dm.VIEW_KEYS}, "br", measure)]
        wrong += [f"[suggested, ISO first angle] {w}" for w in laid_out(model, d, dm.suggest(model, d), "bl", measure, "iso")]
        wrong += [f"[complete, ISO first angle] {w}" for w in laid_out(model, d, {k: "complete" for k in dm.VIEW_KEYS}, "bl", measure, "iso")]
        wrong += [f"[complete, ASME] {w}" for w in laid_out(model, d, {k: "complete" for k in dm.VIEW_KEYS}, "bl", measure, "asme")]
        sheets += 6
        check(f"{path.name}: ten sheets, nothing overlapping, crossing, missing or out of its cell", not wrong, "; ".join(wrong[:4]))

    print("a busy part")
    import check_schematic
    sys.path.insert(0, r"C:\dev\layerwise-schematic-spike")
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from layerwise.model.loader import model_from_shape
    shape = BRepPrimAPI_MakeBox(90.0, 90.0, 6.0).Shape()
    for i in range(8):
        for j in range(8):
            shape = BRepAlgoAPI_Cut(shape, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(10 + 10 * i, 10 + 10 * j, -1), gp_Dir(0, 0, 1)), 3.0, 8.0).Shape()).Shape()
    plate = model_from_shape(Path("busy_plate.step"), shape)
    d = drawing.make(plate)
    dims = dm.plan(plate, d, {k: "complete" for k in dm.VIEW_KEYS})
    check("64 holes become one note", [n.text for n in dims["top"].notes] == ["64 x Ø6 THRU"], str([n.text for n in dims["top"].notes]))
    wrong = laid_out(plate, d, {k: "complete" for k in dm.VIEW_KEYS}, "bl", measure)
    check("and their sixteen positions fit without touching", not wrong, "; ".join(wrong[:4]))
    blind = check_schematic.blind_plate()
    check("an upright plate seen from behind lays out too", not laid_out(blind, drawing.make(blind), {k: "complete" for k in dm.VIEW_KEYS}, "bl", measure))

    print("the hole table")
    import check_dimensions                                    # its scattered-holes plate
    shape = BRepPrimAPI_MakeBox(115.0, 65.0, 5.0).Shape()
    xs = [8, 15, 23, 31, 38, 46, 55, 61, 70, 77, 84, 92, 99, 106]
    ys = [10, 52, 27, 44, 16, 58, 33, 12, 49, 22, 38, 55, 29, 41]
    for i in range(14):
        shape = BRepAlgoAPI_Cut(shape, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(xs[i], ys[i], -1), gp_Dir(0, 0, 1)), 2.0 + i % 2, 7.0).Shape()).Shape()
    drilled = model_from_shape(Path("drilled.step"), shape)
    dd = drawing.make(drilled)
    wrong = laid_out(drilled, dd, {k: "complete" for k in dm.VIEW_KEYS}, "bl", measure)
    check("a plate with fourteen scattered holes lays out clean with its tags", not wrong, "; ".join(wrong[:4]))
    dims = dm.plan(drilled, dd, {k: "standard" for k in dm.VIEW_KEYS})
    _scale, laid, _split = schematic.arrange(dd, dims, measure)
    check("every hole has its tag drawn beside it", sorted(t.s for t in laid["top"][2].tags) == sorted(tag for tag, *_r in dims["top"].table)
          and len(laid["top"][2].tags) == 14)
    import tempfile as _tf
    from PIL import Image as _Image
    from PySide6.QtPdf import QPdfDocument as _Doc
    white = io.BytesIO()
    _Image.new("RGB", (400, 300), (255, 255, 255)).save(white, "PNG")
    two = Path(_tf.mkdtemp(prefix="layerwise_table_")) / "drilled.pdf"
    schematic.build_schematic(two, drilled, PrinterProfile(), {}, ALL_RULES, {"iso": white.getvalue()}, dd, dims)
    doc2 = _Doc(None)
    doc2.load(str(two))
    page1, page2 = (doc2.getAllText(i).text() if doc2.pageCount() > i else "" for i in (0, 1))
    check("its PDF has a second page with the table", doc2.pageCount() == 2 and "HOLE TABLE" in page2 and "A1" in page2 and "B7" in page2
          and "HOLE TABLE ON PAGE 2" in page1, f"{doc2.pageCount()} pages")

    print("the file")
    tmp = Path(tempfile.mkdtemp(prefix="layerwise_layout_"))
    from PIL import Image
    from PySide6.QtCore import QSize
    from PySide6.QtPdf import QPdfDocument
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), (255, 255, 255)).save(buf, "PNG")
    model = load_model(samples.sample_paths()[0])
    d = drawing.make(model)
    plain = tmp / "outline.pdf"
    full = tmp / "complete.pdf"
    schematic.build_schematic(plain, model, PrinterProfile(), {}, ALL_RULES, {"iso": buf.getvalue()}, d,
                              dm.plan(model, d, {k: dm.PLAIN for k in dm.VIEW_KEYS}))
    schematic.build_schematic(full, model, PrinterProfile(), {}, ALL_RULES, {"iso": buf.getvalue()}, d,
                              dm.plan(model, d, {k: "complete" for k in dm.VIEW_KEYS}))
    doc = QPdfDocument(None)
    doc.load(str(full))
    check("the sheet is written as one page, and the complete one holds more than the outline one",
          doc.pageCount() == 1 and full.stat().st_size > plain.stat().st_size + 2000, f"{plain.stat().st_size} and {full.stat().st_size} bytes")
    text = doc.getAllText(0).text()
    check("its dimensions are real text in the PDF, not pictures", "THRU" in text and "MEASURED FROM" in text and "DIMENSIONS PIN" not in text, text[:80])
    check("with no look given the sheet is ISO: first angle", "FIRST ANGLE" in text, text[-200:])
    third = tmp / "asme.pdf"
    schematic.build_schematic(third, model, PrinterProfile(), {}, ALL_RULES, {"iso": buf.getvalue()}, d,
                              dm.plan(model, d, {k: "complete" for k in dm.VIEW_KEYS}, "bl", "asme"),
                              look=schematic.Look("asme", "#C0392B", "#1F5FBF"))
    doc3 = QPdfDocument(None)
    doc3.load(str(third))
    check("an ASME sheet in two colours of the user's is third angle and written", "THIRD ANGLE" in doc3.getAllText(0).text() and doc3.pageCount() == 1)
    check("a colour is #RRGGBB or nothing", schematic.colour("#c0392b") == "#C0392B" and schematic.colour("red") is None
          and schematic.colour(None) is None and schematic.tint("#000000", 0.5) == "#808080")
    import numpy as np
    grey = np.full((4, 4, 3), 255, dtype=np.uint8)
    grey[1:3, 1:3] = (200, 200, 200)
    grey[1, 1] = (100, 100, 100)
    blue = schematic.tinted(grey, "#3D8BD9")
    check("a part colour leaves the paper white, puts the colour on the bright face and a darker shade in the shadow",
          tuple(blue[0, 0]) == (255, 255, 255) and tuple(blue[2, 2]) == (0x3D, 0x8B, 0xD9) and 0 < blue[1, 1, 2] < 0xD9
          and tuple(schematic.tinted(np.full((2, 2, 3), 255, dtype=np.uint8), "#FF0000")[0, 0]) == (255, 255, 255), str(blue[1:3, 1:3].tolist()))
    img = schematic.sheet_image(1485, model, PrinterProfile(), {}, ALL_RULES, {"iso": buf.getvalue()}, d,
                                dm.plan(model, d, {k: "standard" for k in dm.VIEW_KEYS}))
    check("the preview picture is the same sheet", img.width() == 1485 and abs(img.height() - 1050) <= 1)
    card = schematic.view_image(300, 220, d.views["front"], dm.plan(model, d, {"front": "complete"})["front"])
    check("a card picture is drawn", card.width() == 300 and card.height() == 220)
    print("the picker")
    import hashlib
    from PySide6.QtCore import QSettings
    from layerwise.ui.schematic_dialog import SchematicDialog
    store = QSettings(str(tmp / "settings.ini"), QSettings.Format.IniFormat)
    look = lambda b: hashlib.sha1(bytes(b.preview_image.constBits())).hexdigest()      # noqa: E731
    box = SchematicDialog(model, d, PrinterProfile(), {}, ALL_RULES, {"iso": buf.getvalue()}, store)
    check("it opens on the suggested cards, measured from the bottom left", box.levels == dm.suggest(model, d) and box.datum == "bl")
    check("nine cards with their captions, none marked suggested", sum(len(v) for v in box.cards.values()) == 9
          and all("dimension" in b.text() and "suggested" not in b.text() for v in box.cards.values() for b in v.values()))
    check("it opens on ISO / BS 8888 in the sheet's own colours", box.look == schematic.Look("iso", None, None)
          and box.cmb_standard.currentData() == "iso")
    start = look(box)
    box.set_standard("asme")
    asme = look(box)
    check("ASME redraws the sheet and writes THRU", asme != start and any("THRU" in n.text for v in box.dims().values() for n in v.notes))
    box.set_standard("nonsense")
    box.set_colour("line", "#C0392B")
    red = look(box)
    box.set_colour("text", "#1F5FBF")
    check("a line colour and a text colour each redraw it", len({asme, red, look(box)}) == 3
          and box.look == schematic.Look("asme", "#C0392B", "#1F5FBF") and box.swatches["line"]["#C0392B"].isChecked())
    box.set_colour("text", "not a colour")
    box.set_colour("ink", "#000000")
    check("a colour that is not one goes back to the sheet's own, and a third kind is ignored", box.look == schematic.Look("asme", "#C0392B", None))
    box.set_colour("part", "#3D8BD9")
    check("a part colour is taken too (this sheet's picture is blank, so nothing shows of it here)", box.look.part == "#3D8BD9"
          and box.swatches["part"]["#3D8BD9"].isChecked() and not box.swatches["part"][None].isChecked())
    box.set_colour("part", None)
    box.set_colour("line", None)
    box.set_standard("iso")
    check("ISO leaves THRU off and uses the counterbore symbol", look(box) == start
          and not any("THRU" in n.text for v in box.dims().values() for n in v.notes)
          and any("\u2334" in n.text for v in box.dims().values() for n in v.notes))
    first = look(box)
    box.set_all("outline")                           # 0.7.0's fourth card is gone: asking for it changes nothing
    check("the plain outline is not a tier any more", box.levels == box.suggested)
    box.set_all("basic")
    plain = look(box)
    box.set_level("front", "complete")
    check("a card changes its view and the sheet with it", box.levels == {"top": "basic", "front": "complete", "right": "basic"}
          and len({first, plain, look(box)}) == 3)
    box.set_all("complete")
    done, total = dm.defined(model, box.dims())
    check("complete everywhere pins every face of the bracket, and the picker no longer counts them", (done, total) == (51, 51) and not box.lbl_score.text())
    before = look(box)
    box.set_datum("tr")
    check("another corner redraws the sheet", box.datum == "tr" and look(box) != before)
    box.set_level("nonsense", "complete")
    box.set_level("front", "nonsense")
    box.set_datum("zz")
    check("nonsense is ignored", box.levels == {k: "complete" for k in dm.VIEW_KEYS} and box.datum == "tr")
    box.accept()
    again = SchematicDialog(model, d, PrinterProfile(), {}, ALL_RULES, {"iso": buf.getvalue()}, store)
    check("the look is saved with it", schematic.Look.load(store) == schematic.Look("iso", None, None))
    again.set_standard("asme")
    again.set_colour("text", "#111111")
    check("the user's own choice is there next time", again.datum == "tr" and again.levels == {k: "complete" for k in dm.VIEW_KEYS}
          or again.levels == {**again.suggested, **{k: "complete" for k in dm.VIEW_KEYS if again.suggested[k] != "complete"}})
    again.set_all("suggested")
    again.set_datum("bl")
    again.accept()
    fresh = SchematicDialog(model, d, PrinterProfile(), {}, ALL_RULES, {"iso": buf.getvalue()}, store)
    check("the standard and the colours are kept from one sheet to the next", fresh.look == schematic.Look("asme", None, "#111111"))
    check("back on the suggested cards, nothing of the user's is kept", fresh.levels == fresh.suggested and fresh.datum == "bl"
          and store.value("schematic/levels") == "{}")
    store.setValue("schematic/levels", "not json")
    store.setValue("schematic/datum", "??")
    store.setValue("schematic/standard", "din")
    store.setValue("schematic/line_colour", "blue")
    odd = SchematicDialog(model, d, PrinterProfile(), {}, ALL_RULES, {"iso": buf.getvalue()}, store)
    check("spoiled settings do no harm", odd.levels == odd.suggested and odd.datum == "bl" and odd.look == schematic.Look("iso", None, "#111111"))
    painter.end()
    del app
    print(f"{sheets} sheets laid out")
    print("all good" if not FAILED else f"{len(FAILED)} FAILED: " + "; ".join(sorted(set(FAILED))))
    return 0 if not FAILED else 1


if __name__ == "__main__":
    sys.exit(main())
