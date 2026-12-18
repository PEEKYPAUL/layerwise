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
    done, total = dm.defined(model, sheets["complex"])
    check("complex pins every face but the ones nothing can pin yet", done == total - feats.beyond, f"{done} of {total}, {feats.beyond} beyond")
    seen: dict[str, str] = {}
    twice = []
    real = True
    detail = ""
    verts = model.mesh.vertices
    feet = {dm.tok(s.lean, s.foot) for s in feats.slopes} | {dm.tok(2, s.base) for s in feats.slopes}
    centres = {dm.tok(a, f.centre[a]) for f in [*feats.rounds, *feats.slots] for a in range(3) if a != f.axis}
    for key, v in sheets["complex"].items():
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
    flip = sheet_at(model, d, "complex", "tr")
    ok = True
    for key in dm.VIEW_KEYS:
        view = d.views[key]
        a = {(x.horizontal, x.token): x.value for x in sheets["complex"][key].linear if x.rank >= 1}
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
    for path in [*samples.sample_paths(), *parts]:
        print(path.name)
        general(path)

    print("known answers")
    by = {p.name: p for p in samples.sample_paths()}

    def complex_notes(name: str) -> tuple[set[str], tuple[int, int], object]:
        model = load_model(by[name])
        sheet = sheet_at(model, drawing.make(model), "complex")
        return notes_of(sheet), dm.defined(model, sheet), sheet

    notes, score, _ = complex_notes("bracket.step")
    check("the bracket: its three round features and its slot", {"Ø14, Ø6 THRU", "Ø8 THRU", "Ø6 THRU, C'BORE Ø10 x 3",
                                                                 "SLOT 6 x 14 THRU"} <= notes, str(sorted(notes)))
    check("the bracket: its fillet, its drafted boss and its wedge", {"R6", "25°"} <= notes and any("2° DRAFT" in n for n in notes))
    check("the bracket: complex pins all 51 faces", score == (51, 51), str(score))
    notes, score, _ = complex_notes("mounting_plate.step")
    check("the mounting plate: four counterbored holes in one note", "4 x Ø5.5 THRU, C'BORE Ø10 x 2.5" in notes, str(sorted(notes)))
    model = load_model(by["mounting_plate.step"])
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
    notes = notes_of(sheet_at(plate, drawing.make(plate), "simple"))
    check("ten blind holes read as blind, with their depth", notes == {"10 x Ø10 x 3 DEEP"}, str(notes))

    print("turned")
    model = load_model(by["bracket.step"])
    turn = np.eye(4)
    turn[:3, :3] = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]
    model.transform(turn)
    d = drawing.make(model)
    sheet = sheet_at(model, d, "complex")
    done, total = dm.defined(model, sheet)
    feats = dm.features(model)
    check("a quarter turn: the features are read again, and complex still pins all it can", done == total - feats.beyond and total == 51,
          f"{done} of {total}, {feats.beyond} beyond")
    check("and the hole callouts are the same four", {"Ø14, Ø6 THRU", "Ø8 THRU", "Ø6 THRU, C'BORE Ø10 x 3", "SLOT 6 x 14 THRU"} <= notes_of(sheet))

    print("all good" if not FAILED else f"{len(FAILED)} FAILED: " + "; ".join(sorted(set(FAILED))))
    return 0 if not FAILED else 1


if __name__ == "__main__":
    sys.exit(main())
