"""Headless check of check 07 against orientation: the bracket and the holes part in all 24 axis-aligned orientations.

Paul, 24/10/2026: the bracket rotated on its side had a whole cantilever underside painted red by check 07 and the
wizard offered bridging steps for a hole that merely passed through it. A floating hole is a hole over a RECESSED
shoulder (the only free edge of the ceiling is the hole's own rim); a hole through an underside open to the air is
the underside's problem (checks 02 and 08), grey here, and never a wizard target.

For every orientation:
  - the floating holes found are exactly the ones whose counterbore opens downwards in that orientation
    (the plate's Ø5 and Ø6.5 with Z up, the Ø4 with Z down, none on any side; the holes part's Ø6 with Z up or down);
  - every "needs support" finding sits on a ceiling that check 02 fails (the claim is backed);
  - the wizard's floating-hole targets are those same holes, and the recommended option clears each of them.

Run:  python tests/check_rotations.py
"""
from __future__ import annotations

import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np                                                                      # noqa: E402
import trimesh.transformations as tf                                                    # noqa: E402

from layerwise.fix import build_candidate, options_for, targets_from                   # noqa: E402
from layerwise.model import load_model                                                  # noqa: E402
from layerwise.rules import ALL_RULES, PrinterProfile, Severity                         # noqa: E402

MODELS = Path(__file__).resolve().parent / "models"
RULES = {r.id: r for r in ALL_RULES}
# floating holes expected by where the loaded Z axis ends up: +1 (as modelled), -1 (upside down), 0 (on a side)
EXPECT = {
    "dfam_test_bracket.step": {1: {5.0, 6.5}, -1: {4.0}, 0: set()},
    "dfam_test_holes.step": {1: {6.0}, -1: {6.0}, 0: set()},
}
n_checks = 0


def expect(cond: bool, what: str) -> None:
    global n_checks
    n_checks += 1
    if not cond:
        print("  FAIL " + what)
        sys.exit(1)


def orientations():
    seen: set[tuple] = set()
    axes = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
    for (ax, ang), (ax2, ang2) in itertools.product(itertools.product(axes, (0, 90, 180, 270)),
                                                    itertools.product(axes[:2], (0, 90, 180, 270))):
        R = tf.rotation_matrix(np.radians(ang2), ax2) @ tf.rotation_matrix(np.radians(ang), ax)
        key = tuple(np.round(R[:3, :3]).astype(int).ravel())
        if key not in seen:
            seen.add(key)
            yield f"{ax}{ang}+{ax2}{ang2}", R


def members(result):
    for f in result.findings:
        yield from (f.extra.get("members") or [f])


def check_part(name: str, profile: PrinterProfile) -> None:
    src = MODELS / name
    if not src.exists():
        sys.exit(f"{name} missing: run tests/models/make_test_models.py first")
    rows = list(orientations())
    expect(len(rows) == 24, "24 axis-aligned orientations")
    print(f"== {name}")
    for label, R in rows:
        m = load_model(src)
        m.transform(R)
        z_up = int(round(R[2, 2]))
        results = {rid: RULES[rid].run(m, profile) for rid in ("02", "03", "05", "06", "07")}
        r07, r02 = results["07"], results["02"]
        floating = {round(f.value, 1) for f in members(r07) if f.kind == "floating hole"}
        want = EXPECT[name][z_up]
        expect(floating == want, f"{label}: floating holes {sorted(floating)}, expected {sorted(want)}")
        for f in members(r07):
            if f.kind == "hole in an unsupported underside":
                backed = r02.categories[f.triangles] == int(Severity.FAIL)
                expect(bool(backed.any()), f"{label}: '{f.title}' sits on a face check 02 fails")
                expect(f.severity == Severity.SUPPORT, f"{label}: '{f.title}' is grey, not a verdict")
        expect(not any(f.kind == "floating hole" and f.severity != Severity.FAIL for f in members(r07)),
               f"{label}: every floating hole is red")
        targets = [t for t in targets_from(results) if t.kind == "floating hole"]
        expect({round(float(t.data["hole_r"]) * 2, 1) for t in targets} == want,
               f"{label}: wizard floating-hole targets match")
        for t in targets:
            opt = next(o for o in options_for(t, profile) if o.recommended)
            c = build_candidate(m, t, opt, opt.defaults(), RULES["07"], profile, r07)
            expect(c.ok and c.passes, f"{label}: {opt.label} clears Ø{t.data['hole_r'] * 2:.1f} ({c.error or c.verdict})")
        support = sum(1 for f in members(r07) if f.kind == "hole in an unsupported underside")
        through = sum(1 for f in members(r07) if f.kind == "hole through a bridge")
        blind = sum(1 for f in members(r07) if f.kind == "blind hole end")
        print(f"  ok   {label:26s} floating {sorted(floating) or '-'}  support {support}  through-bridge {through}  blind {blind}")


def main() -> None:
    profile = PrinterProfile()
    for name in EXPECT:
        check_part(name, profile)
    print(f"all good ({n_checks} checks)")


if __name__ == "__main__":
    main()
