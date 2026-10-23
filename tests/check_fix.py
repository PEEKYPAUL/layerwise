"""Headless check of Scan and fix on the holes STEP part: every hole option built, validated and judged.

Loads tests/models/dfam_test_holes.step, runs checks 06 and 07, turns their findings into targets, and for
each target tries every option: the solid must build and be valid, and the option's own expectation about the
check must hold (teardrop, diamond, steps and countersink clear it; oversize leaves a horizontal hole amber or
red). Then applies the recommended option to every target in turn, writes the result to STEP, reads it back
and expects checks 06 and 07 to be clean.

Run:  python tests/check_fix.py [--keep]     (--keep leaves dfam_test_holes_fixed.step for the app to open)
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from layerwise.fix import build_candidate, count_flagged, options_for, targets_from     # noqa: E402
from layerwise.model import load_model                                   # noqa: E402
from layerwise.rules import ALL_RULES, PrinterProfile, Severity          # noqa: E402

MODELS = Path(__file__).resolve().parent / "models"
SOURCE = MODELS / "dfam_test_holes.step"
EXPORT = MODELS / "dfam_test_holes_fixed.step"
RULES = {r.id: r for r in ALL_RULES}
EXPECT_CLEARS = {"teardrop": True, "diamond": True, "oversize": False, "steps": True, "countersink": True}


def expect(cond: bool, what: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        sys.exit(1)


def run(model, profile, rids=("06", "07")):
    return {rid: RULES[rid].run(model, profile) for rid in rids}


def main() -> None:
    if not SOURCE.exists():
        sys.exit(f"{SOURCE.name} missing: run tests/models/make_test_models.py first")
    profile = PrinterProfile(layer_height_mm=0.2)
    m = load_model(SOURCE)
    results = run(m, profile)
    targets = targets_from(results)
    print(f"== {SOURCE.name}: {len(targets)} target(s)")
    for t in targets:
        print(f"   [{t.rule_id}] {t.kind}: {t.title} at {t.where}")
    expect([t.kind for t in targets] == ["horizontal hole", "floating hole"], "one horizontal hole and one floating hole")

    print("== every option on every target")
    for t in targets:
        opts = options_for(t, profile)
        expect(len(opts) >= 2 and sum(o.recommended for o in opts) == 1, f"{t.kind}: {len(opts)} options, one recommended")
        for opt in opts:
            t0 = time.perf_counter()
            c = build_candidate(m, t, opt, opt.defaults(), RULES[t.rule_id], profile, results[t.rule_id])
            dt = time.perf_counter() - t0
            expect(c.ok, f"{opt.label}: built in {dt:.2f}s" + (f" ({c.error})" if c.error else ""))
            expect(c.passes == EXPECT_CLEARS[opt.id], f"{opt.label}: {c.verdict}")
            others = {rid: RULES[rid].run(c.model, profile) for rid in ("01", "02", "10")}
            bad = [rid for rid, r in others.items() if r.worst == Severity.FAIL]
            expect(not bad, f"{opt.label}: checks 01, 02 and 10 still pass" + (f" (failing: {bad})" if bad else ""))

    print("== apply the recommended option to every target, then write and read back")
    cur = m
    log = []
    for _ in range(10):
        results = run(cur, profile)
        todo = targets_from(results)
        if not todo:
            break
        t = todo[0]
        opt = next(o for o in options_for(t, profile) if o.recommended)
        c = build_candidate(cur, t, opt, opt.defaults(), RULES[t.rule_id], profile, results[t.rule_id])
        expect(c.ok and c.passes, f"{t.title}: {opt.describe(c.params)} -> {c.verdict}")
        log.append(f"{t.title} at {t.where}: {opt.describe(c.params)}")
        cur = c.model
    expect(len(log) == 2, f"{len(log)} fixes applied")
    final = {rid: RULES[rid].run(cur, profile) for rid in RULES}
    for rid, r in final.items():
        print(f"    [{rid}] {r.worst.name:4s} {r.summary}")
    # After the steps, check 07 reads amber on purpose: the four corner fillers "print a little rough, nothing
    # to change" (the same reading as Paul's hand-modelled sample part). Clean means no floating hole left.
    def clean(res) -> bool:
        return (res["06"].worst == Severity.OK and count_flagged(res["07"], "floating hole") == 0
                and res["07"].worst <= Severity.WARN)
    expect(clean(final), "no horizontal hole and no floating hole left after the fixes")
    cur.export_step(EXPORT)
    back = load_model(EXPORT)
    again = {rid: RULES[rid].run(back, profile) for rid in ("06", "07")}
    expect(clean(again), "still clean after the STEP round trip")
    if "--keep" not in sys.argv:
        EXPORT.unlink(missing_ok=True)
    print("all good")


if __name__ == "__main__":
    main()
