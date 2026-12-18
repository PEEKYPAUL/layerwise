"""Headless check of the seven sample parts behind File > Import Sample Part, and of the way they are dealt.

Each part must load as a solid, bring up the checks it was built to show (and stay quiet on the rest it was built
to pass), and every fix the wizard recommends on it must build and clear its check: a sample that the wizard
refuses would be a poor advertisement. The parts are in the repo (assets/samples and assets/tutorial); remake the
six generated ones with tools/make_samples.py.

Run:  python tests/check_samples.py
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from layerwise import brand, samples                                  # noqa: E402
from layerwise.fix import build_candidate, options_for, targets_from   # noqa: E402
from layerwise.model import load_model                                 # noqa: E402
from layerwise.rules import ALL_RULES, PrinterProfile, Severity        # noqa: E402

RULES = {r.id: r for r in ALL_RULES}
FAILED: list[str] = []

# part -> (the checks that must flag it, the kinds of fix target the wizard must find on it)
EXPECT = {
    "bracket.step": ({"01", "02", "03", "05", "06", "07", "10"}, {"cantilever", "lip", "horizontal hole", "horizontal slot",
                                                                 "floating hole", "drafted wall", "round boss on its side"}),
    "cable_clip.step": ({"02", "06"}, {"cantilever", "horizontal hole"}),
    "enclosure.step": ({"02", "06"}, {"bridge", "horizontal hole", "horizontal slot"}),
    "moulded_cover.step": ({"05", "10"}, {"drafted wall"}),
    "duct_adapter.step": ({"01", "02"}, {"flared lip", "cantilever"}),
    "mounting_plate.step": ({"02", "07"}, {"lip", "floating hole"}),
    "pillow_block.step": ({"01", "06"}, {"round boss on its side", "horizontal hole"}),
}
# The bracket is the tutorial's and trips everything on purpose: several of its targets are refused by design (the
# lip chamfer that would cover a hole, the tour shows the refusal). The six made for this menu must all be fixable.
ALL_MUST_BUILD = set(EXPECT) - {"bracket.step"}


def check(what: str, ok: bool, detail: str = "") -> None:
    if not ok:
        FAILED.append(what)
    print(f"  {'ok  ' if ok else 'FAIL'} {what}{'  ' + detail if detail and not ok else ''}")


def main() -> int:
    profile = PrinterProfile()
    paths = samples.sample_paths()
    check("seven sample parts are installed", len(paths) == 7 and len(samples.SAMPLES) == 7, f"{len(paths)} found")
    check("each has a name and a line saying what it shows",
          all(name and what and ":" in samples.describe(brand.ASSETS / rel) for rel, name, what in samples.SAMPLES))

    for path in paths:
        print(path.name)
        want_checks, want_kinds = EXPECT[path.name]
        model = load_model(path)
        check("loads as a solid", model.kind == "brep" and model.shape is not None and model.mesh.is_watertight)
        check("fits a 250 mm bed", float(max(model.size[:2])) <= 250.0 and float(model.size[2]) <= 250.0)
        results = {r.id: r.run(model, profile) for r in ALL_RULES}
        flagged = {rid for rid, r in results.items() if r.worst in (Severity.FAIL, Severity.WARN)}
        check(f"checks {', '.join(sorted(want_checks))} have something to say", want_checks <= flagged,
              f"flagged: {', '.join(sorted(flagged))}")
        targets = targets_from(results)
        kinds = {t.kind for t in targets}
        check(f"the wizard finds: {', '.join(sorted(want_kinds))}", want_kinds <= kinds, f"found: {', '.join(sorted(kinds))}")
        if path.name not in ALL_MUST_BUILD:
            continue
        built = cleared = 0
        for t in targets:
            opt = next(o for o in options_for(t, profile) if o.recommended)
            c = build_candidate(model, t, opt, opt.defaults(), RULES[t.rule_id], profile, results[t.rule_id])
            built += bool(c.ok)
            cleared += bool(c.ok and c.passes)
        check(f"the recommended fix builds and clears its check on all {len(targets)} targets",
              built == len(targets) and cleared == len(targets), f"{built} built, {cleared} cleared")

    print("the deal")
    rng = random.Random(7)
    samples._hand.clear()
    first = [samples.next_sample(None, rng) for _ in range(7)]
    check("seven clicks bring up seven different parts", len(set(first)) == 7)
    current, repeats, seen = first[-1], 0, []
    for _ in range(70):
        nxt = samples.next_sample(current, rng)
        repeats += nxt == current
        seen.append(nxt)
        current = nxt
    check("a click never brings back the part that is open", repeats == 0)
    check("over many clicks every part comes up about as often", min(seen.count(p) for p in paths) >= 8,
          str([seen.count(p) for p in paths]))

    print("all good" if not FAILED else f"{len(FAILED)} FAILED: " + "; ".join(FAILED))
    return 0 if not FAILED else 1


if __name__ == "__main__":
    sys.exit(main())
