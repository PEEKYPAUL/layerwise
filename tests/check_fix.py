"""Headless check of Scan and fix: every option on every target of the STEP test parts, built, validated, judged.

For each part: run the wizard's checks, turn their findings into targets, and for each target try every option.
The solid must build and be valid, and the option's own expectation must hold (teardrop, diamond, steps,
countersink, chamfer and remove clear their check; oversize and a smaller fillet leave it flagged). Checks 01,
02 and 10 must not go red because of a fix, except where the option's note says so (Remove can leave a
cantilever for check 02). Then the recommended option is applied to every target in turn, the result written to
STEP, read back, and the wizard's checks must be clean.

Run:  python tests/check_fix.py [--keep] [part ...]   (--keep leaves the *_fixed.step files for the app to open;
      a part name such as draft_complex runs only that part)
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from layerwise.fix import build_candidate, count_flagged, options_for, targets_from     # noqa: E402
from layerwise.model import load_model                                                  # noqa: E402
from layerwise.rules import ALL_RULES, PrinterProfile, Severity                         # noqa: E402

MODELS = Path(__file__).resolve().parent / "models"
RULES = {r.id: r for r in ALL_RULES}
WIZARD = ("01", "02", "03", "05", "06", "07")
EXPECT_CLEARS = {"teardrop": True, "diamond": True, "oversize": False, "steps": True, "countersink": True,
                 "chamfer": True, "fillet": False, "remove": True, "top": True, "bottom": True,
                 "square": True, "flat": True, "fill": True, "extend": True, "trim": True,
                 "chamfer_under": True, "trim_lip": True, "corners": True, "peak": True, "fill": True,
                 "wedge": True, "join": True, "support": True}
# Where a part's geometry changes what an option can do: the low window's corners only bring the bridge to amber
EXPECT_HERE = {"dfam_test_window_low.step": {"corners": False}}
ONE_OPTION = {"off the plate", "cantilever", "unsupported ceiling"}       # kinds with a single way to fix them
# Targets that only appear once another is fixed: the stem of the T hangs from the arm until the arm has its corners.
# And one that goes when another is fixed: the wedge under the tutorial bracket's shelf buries the fillet under it.
# And one that a fix makes on purpose: a boss squared off has a flat underside, which is there to stand a support under.
LATER = {"dfam_test_window_tee.step": 1, "dfam_test_tutorial.step": 0, "dfam_test_boss.step": 1}     # (tutorial: the wedge buries a fillet, the squared boss gains a support)
MAY_REDDEN = {"remove": {"02"}, "fillet": {"02"}, "square": {"02"}, "flat": {"02"},    # options whose note admits a knock-on finding
              "trim": {"10"}}                                                           # a thin skin cut flat gets a feather edge inside
# (kind, option) pairs the clearance check refuses on a part: a feature behind the fix (Paul, 08/12/2026, the tutorial
# bracket's lip runs over the wall's hole, slot and boss bore). The option must come back not built, naming it.
# A bridge's corners are refused the same way when the wall under it is too low for them (the low window).
# A wedge under a shelf is refused the same way when the wall under it has a hole in it (the bracket's two holes).
BLOCKED = {"dfam_test_tutorial.step": {("lip", "chamfer_under")},
           "dfam_test_bracket.step": {("cantilever", "wedge")},
           "dfam_test_shelf_hole.step": {("fillet under an overhang", "chamfer"), ("fillet under an overhang", "fillet"),
                                         ("cantilever", "wedge"), ("cantilever", "join")},   # the hole is behind both
           "dfam_test_window_low.step": {("bridge", "peak")}}
PARTS = {
    "dfam_test_holes.step": ["horizontal hole", "floating hole"],
    "dfam_test_fillet.step": ["fillet under an overhang"],
    "dfam_test_draft.step": ["drafted wall"] * 4,
    "dfam_test_bracket.step": ["cantilever"] + ["horizontal hole"] * 4 + ["floating hole"] * 2,
    "dfam_test_draft_complex.step": ["drafted wall"] * 14,
    "dfam_test_boss.step": ["round boss on its side", "horizontal hole"],
    "dfam_test_bellmouth.step": ["flared lip", "cantilever"],     # (the flange hangs 5 mm out all round: a support ring)
    "dfam_test_slot.step": ["horizontal slot", "horizontal slot", "curved fillet", "cantilever", "unsupported ceiling"],
    "dfam_test_lip.step": ["lip", "lip"],
    "dfam_test_tutorial.step": ["drafted wall"] * 4 + ["floating hole", "horizontal hole", "horizontal hole",
                                "round boss on its side", "horizontal slot", "lip", "fillet under an overhang",
                                "cantilever"],
    "dfam_test_shelf_hole.step": ["fillet under an overhang", "horizontal hole", "cantilever"],
    "dfam_test_window.step": ["bridge", "bridge", "bridge"],
    "dfam_test_window_low.step": ["bridge"],
    "dfam_test_window_round.step": ["bridge"],
    "dfam_test_window_mid.step": ["bridge", "bridge"],
    "dfam_test_window_tee.step": ["bridge"],
    "dfam_test_offplate.step": ["off the plate"],
    "dfam_test_shelf.step": ["cantilever"] * 3,
    "dfam_test_shelf_window.step": ["cantilever"],
    "dfam_test_shelf_twin.step": ["cantilever"] * 4,
    "dfam_test_shelf_frames.step": ["cantilever"] * 2,
    "dfam_test_shelf_plate.step": ["cantilever"] * 3,
}


def expect(cond: bool, what: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        sys.exit(1)


def run(model, profile, rids=WIZARD):
    return {rid: RULES[rid].run(model, profile) for rid in rids}


def worst_but_lips(r) -> Severity:
    """The worst finding that is not a lip: the lips are targets of their own, fixed one at a time, so the ones
    still waiting must not count as check 02 going red because of a fix."""
    sev = [f.severity for f in r.findings if f.kind != "lip"]
    return max(sev) if sev else Severity.OK


def fixable(result, kind: str) -> int:
    """Flagged findings of this kind that carry fix geometry (a long bridge that is not a plain rectangle has none
    and is not the wizard's to clear)."""
    return sum(1 for f in result.findings for m in (f.extra.get("members") or [f])
               if m.kind == kind and m.severity > Severity.OK and "fix" in m.extra)


def clean(res, left: dict[str, int] | None = None) -> bool:
    """No flagged target kinds left, bar the ones the clearance check left for support (`left`: kind -> count);
    check 07 may read amber for the corner fillers the steps create."""
    left = left or {}
    return (count_flagged(res["06"], "horizontal hole") == left.get("horizontal hole", 0)
            and count_flagged(res["06"], "horizontal slot") == 0
            and count_flagged(res["07"], "floating hole") == 0
            and count_flagged(res["01"], "round boss on its side") == 0 and count_flagged(res["01"], "flared lip") == 0
            and count_flagged(res["03"], "fillet under an overhang") == left.get("fillet under an overhang", 0)
            and count_flagged(res["03"], "curved fillet") == 0
            and count_flagged(res["05"], "drafted wall") == 0 and count_flagged(res["02"], "lip") == left.get("lip", 0)
            and fixable(res["02"], "bridge") == left.get("bridge", 0)
            and fixable(res["02"], "off the plate") == 0
            and fixable(res["02"], "cantilever") == left.get("cantilever", 0)
            and res["07"].worst <= Severity.WARN)


def check_part(name: str, kinds: list[str], profile: PrinterProfile) -> None:
    src = MODELS / name
    if not src.exists():
        sys.exit(f"{name} missing: run tests/models/make_test_models.py first")
    m = load_model(src)
    results = run(m, profile)
    targets = targets_from(results)
    print(f"== {name}: {len(targets)} target(s)")
    for t in targets:
        print(f"   [{t.rule_id}] {t.kind}: {t.title} at {t.where}")
    expect(sorted(t.kind for t in targets) == sorted(kinds), f"targets are {kinds}")
    red_before = {rid for rid in ("01", "02", "10") if worst_but_lips(RULES[rid].run(m, profile)) == Severity.FAIL}

    blocked = BLOCKED.get(name, set())
    for t in targets:
        opts = options_for(t, profile)
        expect(len(opts) >= (1 if t.kind in ONE_OPTION else 2) and sum(o.recommended for o in opts) == 1,
               f"{t.kind}: {len(opts)} option(s), one recommended")
        for opt in opts:
            t0 = time.perf_counter()
            c = build_candidate(m, t, opt, opt.defaults(), RULES[t.rule_id], profile, results[t.rule_id])
            dt = time.perf_counter() - t0
            if (t.kind, opt.id) in blocked:
                expect(not c.ok and "Left as it is" in c.error, f"{opt.label}: refused, left for support ({c.error})")
                continue
            expect(c.ok, f"{opt.label}: built in {dt:.2f}s" + (f" ({c.error})" if c.error else ""))
            expect(c.passes == EXPECT_HERE.get(name, {}).get(opt.id, EXPECT_CLEARS[opt.id]), f"{opt.label}: {c.verdict}")
            others = {rid: RULES[rid].run(c.model, profile) for rid in ("01", "02", "10")}
            bad = [rid for rid, r in others.items() if worst_but_lips(r) == Severity.FAIL and rid not in red_before
                   and rid not in MAY_REDDEN.get(opt.id, set())]
            expect(not bad, f"{opt.label}: checks 01, 02 and 10 no worse" + (f" (newly failing: {bad})" if bad else ""))

    print("   -- apply the recommended option to every target, then write and read back")
    cur = m
    n = 0
    skipped: set = set()
    dealt: set = set()                           # applied and still flagged by design: done with, as in the wizard
    for _ in range(50):
        res = run(cur, profile)
        todo = [t for t in targets_from(res) if t.key not in skipped and t.key not in dealt]
        if not todo:
            break
        t = todo[0]
        opt = next(o for o in options_for(t, profile) if o.recommended)
        if (t.kind, opt.id) in blocked:
            skipped.add(t.key)                   # as the wizard's Apply to all does: left for support
            continue
        c = build_candidate(cur, t, opt, opt.defaults(), RULES[t.rule_id], profile, res[t.rule_id])
        expect(c.ok and c.passes == EXPECT_HERE.get(name, {}).get(opt.id, True),
               f"{t.title}: {opt.describe(c.params)} -> {c.verdict}")
        cur = c.model
        n += 1
        if not c.passes:
            dealt.add(t.key)
    expect(n == len(targets) - len(skipped) + LATER.get(name, 0), f"{n} fixes applied, {len(skipped)} left for support")
    left: dict[str, int] = {}
    for k in skipped | dealt:
        left[k[1]] = left.get(k[1], 0) + 1
    # a boolean can come back "valid" with a face the mesher will not touch (a corner fused a hair off its wall
    # left spikes of the old ceiling, the filter housing, 10/12/2026): the mesh must still close
    expect(cur.mesh.is_watertight or not m.mesh.is_watertight, "the fixed part's mesh is still watertight")
    final = run(cur, profile)
    for rid, r in final.items():
        print(f"      [{rid}] {r.worst.name:4s} {r.summary}")
    expect(clean(final, left), "nothing flagged left for the wizard" + (f" (bar {left} for support)" if left else ""))
    out = MODELS / (src.stem + "_fixed.step")
    cur.export_step(out)
    back = load_model(out)
    expect(clean(run(back, profile), left), "still clean after the STEP round trip")
    if "--keep" not in sys.argv:
        out.unlink(missing_ok=True)


def check_fused_ring(profile: PrinterProfile) -> None:
    """The chamfer's fallback for a ring fillet the kernel will not remove (Paul's cowl, 29/10/2026): a revolved
    triangle fused into the corner. The slot part's boss-root ring removes fine, so the fallback is called directly
    here: the solid must stay valid, check 03 must clear, and checks 01, 02 and 10 must not go red."""
    from layerwise.fix.fillets import _fused_ring_chamfer
    from layerwise.model.step_loader import check_shape
    src = MODELS / "dfam_test_slot.step"
    m = load_model(src)
    t = next(x for x in targets_from(run(m, profile, ("03",))) if x.kind == "curved fillet")
    print(f"== {src.name}: fused chamfer on {t.title}")
    red_before = {rid for rid in ("01", "02", "10") if RULES[rid].run(m, profile).worst == Severity.FAIL}
    shape = _fused_ring_chamfer(m, t, float(t.data["radius"]))
    valid, n = check_shape(shape)
    expect(valid and n == 1, f"fused chamfer: valid solid ({n} solid)")
    new = m.rebuild_from_shape(shape)
    expect(count_flagged(RULES["03"].run(new, profile), "curved fillet") == 0, "fused chamfer: clears check 03")
    bad = [rid for rid in ("01", "02", "10") if RULES[rid].run(new, profile).worst == Severity.FAIL and rid not in red_before]
    expect(not bad, "fused chamfer: checks 01, 02 and 10 no worse" + (f" (newly failing: {bad})" if bad else ""))


def _volume(solid) -> float:
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    props = GProp_GProps()
    (getattr(BRepGProp, "VolumeProperties_s", None) or BRepGProp.VolumeProperties)(solid, props)
    return abs(float(props.Mass()))


def check_support(layer: float) -> None:
    """Custom support (Paul, 14/12/2026): a body of its own between a hanging face and the top under it, one layer
    of air above and below. On the twin part every cantilever gets one, one after another: the part itself must
    come through untouched, each body must stand exactly a layer clear top and bottom, the checks must read the
    faces as held, and all of it must survive the STEP round trip. Then the mixed case: one support, and the
    other three fixed the usual way beside it (a fix that edits the part must leave the support body alone)."""
    from layerwise.model.step_loader import check_shape, solids_of
    from layerwise.rules.geometry import held_undersides
    profile = PrinterProfile(layer_height_mm=layer)
    src = MODELS / "dfam_test_shelf_twin.step"
    m = load_model(src)
    print(f"== {src.name}: custom supports at {layer:g} mm layers")
    part = _volume(m.shape)

    def one(cur, want: str):
        res = run(cur, profile, ("02",))
        todo = [t for t in targets_from(res) if t.kind == "cantilever"]
        if not todo:
            return None
        opts = options_for(todo[0], profile)
        opt = next((o for o in opts if o.id == want), None) or next(o for o in opts if o.recommended)
        c = build_candidate(cur, todo[0], opt, opt.defaults(), RULES["02"], profile, res["02"])
        expect(c.ok and c.passes is True, f"{todo[0].title}: {opt.describe(c.params)} -> {c.verdict}")
        return c.model

    cur, n = m, 0
    while (nxt := one(cur, "support")) is not None:
        cur, n = nxt, n + 1
    solids = solids_of(cur.shape)
    valid, _ = check_shape(cur.shape)
    expect(n == 4 and len(solids) == 5 and valid, f"{n} supports: the part and {len(solids) - 1} bodies beside it, valid")
    expect(abs(_volume(solids[0]) - part) < 1e-6, "the part itself is unchanged")
    held = held_undersides(cur)
    expect(len(held) == 8 and all(abs(h.gap - layer) < 0.005 for h in held),
           f"one layer of air above and below each body ({sorted({round(h.gap, 3) for h in held})} mm)")
    expect(cur.mesh.is_watertight, "the mesh is still watertight")
    after = {rid: RULES[rid].run(cur, profile) for rid in ("01", "02", "08", "10")}
    expect(all(r.worst <= Severity.OK for r in after.values()), "checks 01, 02, 08 and 10 are clean")
    out = MODELS / (src.stem + "_supported.step")
    cur.export_step(out)
    back = load_model(out)
    expect(len(solids_of(back.shape)) == 5 and RULES["02"].run(back, profile).worst <= Severity.OK
           and len(held_undersides(back)) == 8, "five solids, clean and held after the STEP round trip")
    if "--keep" not in sys.argv:
        out.unlink(missing_ok=True)

    cur = one(m, "support")
    for _ in range(3):
        cur = one(cur, "")
    solids = solids_of(cur.shape)
    valid, _ = check_shape(cur.shape)
    expect(len(solids) == 2 and valid and one(cur, "") is None and cur.mesh.is_watertight,
           "one support, three fixes that edit the part beside it: two solids, valid, nothing left flagged")
    expect(_volume(solids[0]) > part, "the edits went into the part, not the support body")


def check_plate_support(layer: float) -> None:
    """Custom support from the build plate (0.6.15): with none of the part under a hanging face the block stands
    on the plate, with a layer of air under the face and none under itself. All three features of the plate part
    get one; and a block too tall for its width is refused."""
    from layerwise.fix import supports
    from layerwise.fix.clearance import Blocked
    from layerwise.model.step_loader import solids_of, tessellate
    from layerwise.rules.geometry import held_undersides, support_bodies
    profile = PrinterProfile(layer_height_mm=layer)
    src = MODELS / "dfam_test_shelf_plate.step"
    m = load_model(src)
    print(f"== {src.name}: custom supports from the build plate at {layer:g} mm layers")
    part = _volume(m.shape)
    cur, n = m, 0
    for _ in range(6):
        res = run(cur, profile, ("02",))
        todo = [t for t in targets_from(res) if t.kind == "cantilever"]
        if not todo:
            break
        expect(todo[0].data.get("plate") is not None and not todo[0].data.get("below"),
               f"{todo[0].title}: only the plate under it, {todo[0].data['plate']:.0f} mm down")
        opt = next(o for o in options_for(todo[0], profile) if o.id == "support")
        if n == 0:
            keep, supports.SLENDER = supports.SLENDER, 1.5
            try:
                from layerwise.rules.geometry import face_tables
                supports.footprint(cur, face_tables(cur).tris(int(todo[0].data["face"])), layer, 0.4, profile.line_width_mm)
                refused = ""
            except Blocked as exc:
                refused = str(exc)
            finally:
                supports.SLENDER = keep
            expect("too tall and thin" in refused, f"a block too tall for its width is refused ({refused})")
        c = build_candidate(cur, todo[0], opt, opt.defaults(), RULES["02"], profile, res["02"])
        expect(c.ok and c.passes is True, f"{todo[0].title}: {opt.describe(c.params)} -> {c.verdict}")
        cur, n = c.model, n + 1
    solids = solids_of(cur.shape)
    expect(n == 3 and len(solids) == 4 and abs(_volume(solids[0]) - part) < 1e-6,
           f"{n} supports beside the part, which is unchanged")
    feet = [float(tessellate(s)[0].bounds[0][2]) for s in solids[1:]]
    held = held_undersides(cur)
    expect(all(abs(z) < 1e-6 for z in feet) and len(held) == 3 and all(abs(h.gap - layer) < 0.005 for h in held),
           f"each stands on the plate with one layer of air under its face ({sorted({round(h.gap, 3) for h in held})} mm)")
    expect(int(support_bodies(cur).sum()) == sum(len(tessellate(s)[0].faces) for s in solids[1:]),
           "all three are read as support bodies (check 10 leaves them alone)")
    after = {rid: RULES[rid].run(cur, profile) for rid in ("01", "02", "08", "10")}
    expect(all(r.worst <= Severity.OK for r in after.values()) and cur.mesh.is_watertight,
           "checks 01, 02, 08 and 10 are clean and the mesh is watertight")


def main() -> None:
    profile = PrinterProfile(layer_height_mm=0.2)
    only = {a for a in sys.argv[1:] if not a.startswith("--")}
    for name, kinds in PARTS.items():
        if only and not any(name == f"dfam_test_{a}.step" or name == a for a in only):
            continue
        check_part(name, kinds, profile)
    if not only or "slot" in only:
        check_fused_ring(profile)
    if not only or "support" in only:
        check_support(0.2)
        check_support(0.3)
        check_plate_support(0.2)
    print("all good")


if __name__ == "__main__":
    main()
