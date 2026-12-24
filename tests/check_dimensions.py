"""Headless check of what the schematics sheet dimensions (dimensions.py): the features read off the solid, the
four levels, and the score.

On every STEP test part and sample part: each level says at least as much as the one before; every position is
measured from the datum to something that is really there, with the right figure; no level is measured in two
views; and the figures follow the datum corner. Then known answers: the callouts of parts built to a drawing.

Run:  python tests/models/make_test_models.py   (once)      python tests/check_dimensions.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from layerwise import dimensions as dm, drawing, samples      # noqa: E402
from layerwise.model import load_model                        # noqa: E402

MODELS = ROOT / "tests" / "models"
FAILED: list[str] = []


def check(what: str, ok: bool, detail: str = "") -> None:
    if not ok:
        FAILED.append(what)
    print(f"  {'ok  ' if ok else 'FAIL'} {what}{'  ' + detail if detail and not ok else ''}")


def sheet_at(model, d, level: str, datum: str = "bl"):
    return dm.plan(model, d, {k: level for k in dm.VIEW_KEYS}, datum)


def notes_of(sheet) -> set[str]:
    return {n.text for v in sheet.values() for n in v.notes}


def general(path: Path) -> None:
    model = load_model(path)
    d = drawing.make(model)
    feats = dm.features(model)
    check("every face has something that would pin it", set(feats.needs) == set(model.faces))
    sheets = {lv: sheet_at(model, d, lv) for lv in dm.LEVELS}
    scores = [dm.defined(model, sheets[lv])[0] for lv in dm.LEVELS]
    counts = [sum(v.count for v in sheets[lv].values()) for lv in dm.LEVELS]
    check("each level says at least as much as the one before", scores == sorted(scores) and counts == sorted(counts),
          f"defined {scores}, dimensions {counts}")
    done, total = dm.defined(model, sheets["complete"])
    left_out = sum(v.left_out for v in sheets["complete"].values())
    check("complete pins every face but the ones nothing can pin yet (or that a full view had no room for)",
          done == total - feats.beyond if not left_out else total - feats.beyond - 2 * left_out - 4 <= done < total - feats.beyond,
          f"{done} of {total}, {feats.beyond} beyond, {left_out} left out")
    check("no view holds more than it can show", all(sum(x.horizontal for x in v.linear) <= dm.SIDE_MOST
                                                     and sum(not x.horizontal for x in v.linear) <= dm.SIDE_MOST
                                                     and len(v.notes) <= dm.NOTES_MOST for v in sheets["complete"].values()))
    seen: dict[str, str] = {}
    twice = []
    real = True
    detail = ""
    verts = model.mesh.vertices
    feet = {dm.tok(s.lean, s.foot) for s in feats.slopes} | {dm.tok(2, s.base) for s in feats.slopes}
    centres = {dm.tok(a, f.centre[a]) for f in [*feats.rounds, *feats.slots] for a in range(3) if a != f.axis}
    for key, v in sheets["complete"].items():
        view = d.views[key]
        ua, va = int(np.argmax(np.abs(view.xdir))), int(np.argmax(np.abs(view.ydir)))
        for x in v.linear:
            if x.rank >= 2:
                if x.token in seen:
                    twice.append(f"{x.token} in {seen[x.token]} and {key}")
                seen[x.token] = key
            axis = ua if x.horizontal else va
            sign = float(np.sign((view.xdir if x.horizontal else view.ydir)[axis]))
            coord = x.at * sign                                        # back to the model's own coordinate
            zero = (view.box[0] if x.horizontal else view.box[2])
            there = bool((np.abs(verts[:, axis] - coord) < 0.03).any()) or x.token in feet or x.token in centres
            if abs(x.value - abs(x.at - zero)) > 1e-6 or x.token != dm.tok(axis, coord) or not there:
                real, detail = False, f"{key} {x.token} value {x.value:.2f}"
    check("no level is measured in two views", not twice, "; ".join(twice[:3]))
    check("every figure is the true distance from the datum to something that is there", real, detail)
    flip = sheet_at(model, d, "complete", "tr")
    ok = True
    for key in dm.VIEW_KEYS:
        view = d.views[key]
        a = {(x.horizontal, x.token): x.value for x in sheets["complete"][key].linear if x.rank >= 1}
        b = {(x.horizontal, x.token): x.value for x in flip[key].linear if x.rank >= 1}
        for (horizontal, token), value in a.items():
            moved = (key != "right") if horizontal else (key != "top")     # those two sides are always the front's
            span = view.width if horizontal else view.height
            if (horizontal, token) in b and abs((value + b[(horizontal, token)] if moved else value - b[(horizontal, token)])
                                                 - (span if moved else 0.0)) > 1e-6:
                ok = False
    check("measured from the opposite corner, every figure is the rest of the way across", ok)
    sug = dm.suggest(model, d)
    check("a level is suggested for each view", set(sug) == set(dm.VIEW_KEYS) and all(s in dm.LEVELS for s in sug.values()))


def main() -> int:
    parts = sorted(MODELS.glob("*.step"))
    if not parts:
        print("The test parts are missing. Make them first: python tests/models/make_test_models.py")
        return 1
    for path in [*samples.sample_paths(), *parts, *sorted(MODELS.glob("*.stl"))]:
        print(path.name)
        general(path)

    print("known answers")
    by = {p.name: p for p in samples.sample_paths()}

    def complex_notes(name: str) -> tuple[set[str], tuple[int, int], object]:
        model = load_model(by[name])
        sheet = sheet_at(model, drawing.make(model), "complete")
        return notes_of(sheet), dm.defined(model, sheet), sheet

    notes, score, _ = complex_notes("bracket.step")
    check("the bracket: its three round features and its slot", {"Ø14, Ø6 THRU", "Ø8 THRU", "Ø6 THRU, C'BORE Ø10 x 3",
                                                                 "SLOT 6 x 14 THRU"} <= notes, str(sorted(notes)))
    check("the bracket: its fillet, its drafted boss and its wedge", {"R6", "25°"} <= notes and any("2° DRAFT" in n for n in notes))
    check("the bracket: complete pins all 51 faces", score == (51, 51), str(score))
    notes, score, _ = complex_notes("mounting_plate.step")
    check("the mounting plate: four counterbored holes in one note", "4 x Ø5.5 THRU, C'BORE Ø10 x 2.5" in notes, str(sorted(notes)))
    plain = "4 x Ø5.5 THRU, C'BORE Ø10 x 2.5"
    check("a callout as each standard writes it", dm.styled(plain, "iso") == "4x Ø5.5 \u2334 Ø10 \u21a7 2.5"
          and dm.styled(plain, "asme") == "4X Ø5.5 THRU \u2334 Ø10 \u21a7 2.5" and dm.styled(plain, None) == plain
          and dm.styled("10 x Ø10 x 3 DEEP", "iso") == "10x Ø10 \u21a7 3" and dm.styled("A: 7 x Ø4 THRU", "asme") == "A: 7X Ø4 THRU"
          and dm.styled("SLOT 6 x 14 THRU", "iso") == "SLOT 6 x 14" and dm.styled("SLOT 6 x 14 x 5 DEEP", "asme") == "SLOT 6 x 14 \u21a7 5"
          and dm.styled("Ø14, Ø6 THRU", "iso") == "Ø14, Ø6" and dm.styled("R6", "iso") == "R6" and dm.styled("2 x 2° DRAFT", "iso") == "2x 2° DRAFT",
          f"{dm.styled(plain, 'iso')} | {dm.styled(plain, 'asme')}")
    model = load_model(by["mounting_plate.step"])
    iso = notes_of(dm.plan(model, drawing.make(model), {k: "standard" for k in dm.VIEW_KEYS}, "bl", "iso"))
    check("and the whole sheet is written that way when a standard is named", "4x Ø5.5 \u2334 Ø10 \u21a7 2.5" in iso, str(sorted(iso)))
    check("the mounting plate: standard already pins it all", dm.defined(model, sheet_at(model, drawing.make(model), "standard")) == (44, 44))
    notes, _score, _ = complex_notes("enclosure.step")
    check("the enclosure: standoffs with blind holes, a connector hole, three slots",
          {"4 x Ø7, Ø2.8 x 7 DEEP", "Ø12 THRU", "3 x SLOT 6 x 16 THRU"} <= notes, str(sorted(notes)))
    notes, _score, _ = complex_notes("pillow_block.step")
    check("the pillow block: the boss with its bore, two fixing holes", {"Ø26, Ø13 THRU", "2 x Ø6.5 THRU"} <= notes, str(sorted(notes)))
    notes, score, _ = complex_notes("duct_adapter.step")
    check("the duct adapter: four bolt holes, and its flared skins left unpinned", "4 x Ø4.5 THRU" in notes and score[0] == score[1] - 2,
          f"{sorted(notes)} {score}")
    notes, _score, sheet = complex_notes("moulded_cover.step")
    figures = {dm.num(x.value) for v in sheet.values() for x in v.linear}
    check("the moulded cover: its plinth measured to the true corner under the fillet, not to the fillet's edge",
          not ({"22.1", "77.9", "6.9"} & figures) and {"R3" in n for n in notes} == {True, False} | {True}, str(sorted(figures)))
    notes, _score, _ = complex_notes("cable_clip.step")
    check("the cable clip: the tie hole on its side, two fixing holes", {"Ø5 THRU", "2 x Ø4.5 THRU"} <= notes, str(sorted(notes)))

    import check_schematic
    plate = check_schematic.blind_plate()
    notes = notes_of(sheet_at(plate, drawing.make(plate), "basic"))
    check("ten blind holes read as blind, with their depth", notes == {"10 x Ø10 x 3 DEEP"}, str(notes))

    print("a mesh against its STEP twin")
    import tempfile
    twins = [(MODELS / f"dfam_test_{n}.stl", MODELS / f"dfam_test_{n}.step") for n in ("holes", "draft")]   # the same shape twice
    for n in ("mounting_plate", "cable_clip"):                       # and two samples saved as STL, as the app would
        step = by[f"{n}.step"]
        stl = Path(tempfile.mkdtemp(prefix="layerwise_twin_")) / f"{n}.stl"
        load_model(step).mesh.export(str(stl))
        twins.append((stl, step))
    for stl, step in twins:
        name = stl.stem
        a, b = load_model(stl), load_model(step)
        da, db = drawing.make(a), drawing.make(b)
        if not np.allclose(da.front, db.front):
            print(f"  --   {name}: the two were given different fronts, not compared")
            continue
        sa, sb = sheet_at(a, da, "standard"), sheet_at(b, db, "standard")
        fig = lambda s: {k: sorted(dm.num(round(x.value, 1)) for x in v.linear) for k, v in s.items()}      # noqa: E731
        check(f"{name}: the STL gives the notes and the figures of the STEP at standard", notes_of(sa) == notes_of(sb) and fig(sa) == fig(sb),
              f"{sorted(notes_of(sa))} {fig(sa)} against {sorted(notes_of(sb))} {fig(sb)}")
    step = by["enclosure.step"]                                      # thin walls: the mesh fit misses its short slots
    stl = Path(tempfile.mkdtemp(prefix="layerwise_twin_")) / "enclosure.stl"
    load_model(step).mesh.export(str(stl))
    a, b = load_model(stl), load_model(step)
    sa, sb = sheet_at(a, drawing.make(a), "standard"), sheet_at(b, drawing.make(b), "standard")
    figs = lambda s: {dm.num(round(x.value, 1)) for v in s.values() for x in v.linear}      # noqa: E731
    check("where a mesh cannot find a feature (the short slots) it makes no note of it, and still measures the window",
          notes_of(sa) <= notes_of(sb) and {"12", "42", "62"} <= figs(sa), f"{sorted(notes_of(sa) - notes_of(sb))} {sorted(figs(sa))}")
    print(stl.name + " (a mesh)")
    general(stl)                                                   # and every figure it does give is to something there
    mesh = load_model(MODELS / "dfam_test_holes.stl")
    check("a mesh has no faces to count", dm.defined(mesh, sheet_at(mesh, drawing.make(mesh), "complete")) == (0, 0))

    print("the hole table")
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from layerwise.model.loader import model_from_shape
    xs = [8, 15, 23, 31, 38, 46, 55, 61, 70, 77, 84, 92, 99, 106]
    ys = [10, 52, 27, 44, 16, 58, 33, 12, 49, 22, 38, 55, 29, 41]

    def drilled(n: int):
        shape = BRepPrimAPI_MakeBox(115.0, 65.0, 5.0).Shape()
        for i in range(n):
            shape = BRepAlgoAPI_Cut(shape, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(xs[i], ys[i], -1), gp_Dir(0, 0, 1)), 2.0 + i % 2, 7.0).Shape()).Shape()
        return model_from_shape(Path("drilled.step"), shape)

    few = drilled(10)
    top = sheet_at(few, drawing.make(few), "standard")["top"]
    check("ten scattered holes are still measured along the view", not top.table and sum(x.rank == 1 for x in top.linear) == 20)
    many = drilled(14)
    dmany = drawing.make(many)
    sheet = sheet_at(many, dmany, "standard")
    top = sheet["top"]
    check("fourteen go in a table: each tagged, none measured along the view", len(top.table) == 14 and len(top.tags) == 14
          and not any(x.rank == 1 for x in top.linear), f"{len(top.table)} rows, {sum(x.rank == 1 for x in top.linear)} along the view")
    check("the two sizes are lettered A and B", {n.text for n in top.notes} == {"A: 7 x Ø4 THRU", "B: 7 x Ø6 THRU"}, str({n.text for n in top.notes}))
    rows = {(round(x, 2), round(y, 2)): (tag, what) for tag, x, y, what in top.table}
    check("the table gives each hole's place from the datum", rows.get((8.0, 10.0), ("", ""))[1] == "Ø4 THRU" and rows.get((106.0, 41.0), ("", ""))[1] == "Ø6 THRU"
          and len(rows) == 14, str(sorted(rows)[:3]))
    check("and that counts: the sheet pins every face", dm.defined(many, sheet)[0] == dm.defined(many, sheet)[1])
    other = sheet_at(many, dmany, "standard", "tr")["top"]
    back = {tag: (x, y) for tag, x, y, _w in other.table}
    check("from the right the table's X is the rest of the way across (a top view's Y is always from the front)",
          all(abs(x + back[tag][0] - 115.0) < 1e-6 and abs(y - back[tag][1]) < 1e-6 for tag, x, y, _w in top.table))

    check("a size a hair off a tenth is written as the tenth, a designer's odd size is left alone",
          (dm.size(10.04), dm.size(9.96), dm.size(6.35), dm.size(12.25), dm.size(8.0)) == ("10", "10", "6.35", "12.25", "8"))

    print("after Scan and Fix")
    from layerwise.fix import build_candidate, options_for, targets_from
    from layerwise.rules import ALL_RULES, PrinterProfile
    part = load_model(MODELS / "dfam_test_holes.step")
    rule = next(r for r in ALL_RULES if r.id == "06")
    before = rule.run(part, PrinterProfile())
    target = next(t for t in targets_from({"06": before}) if t.kind == "horizontal hole")
    option = next(o for o in options_for(target, PrinterProfile()) if o.id == "teardrop")
    fixed = build_candidate(part, target, option, option.defaults(), rule, PrinterProfile(), before).model
    d = drawing.make(fixed)
    sheet = sheet_at(fixed, d, "standard")
    check("a hole given a teardrop roof is still called out as the hole it is", "Ø10 THRU" in notes_of(sheet), str(sorted(notes_of(sheet))))
    check("still has its centre cross, and is still placed", any(abs(m[2] - 5.0) < 0.05 for m in d.views["front"].marks)
          and {"30", "15"} <= {dm.num(x.value) for x in sheet["front"].linear}, str([dm.num(x.value) for x in sheet["front"].linear]))

    print("turned")
    model = load_model(by["bracket.step"])
    turn = np.eye(4)
    turn[:3, :3] = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]
    model.transform(turn)
    d = drawing.make(model)
    sheet = sheet_at(model, d, "complete")
    done, total = dm.defined(model, sheet)
    feats = dm.features(model)
    check("a quarter turn: the features are read again, and complete still pins all it can", done == total - feats.beyond and total == 51,
          f"{done} of {total}, {feats.beyond} beyond")
    check("and the hole callouts are the same four", {"Ø14, Ø6 THRU", "Ø8 THRU", "Ø6 THRU, C'BORE Ø10 x 3", "SLOT 6 x 14 THRU"} <= notes_of(sheet))

    print("all good" if not FAILED else f"{len(FAILED)} FAILED: " + "; ".join(sorted(set(FAILED))))
    return 0 if not FAILED else 1


if __name__ == "__main__":
    sys.exit(main())
