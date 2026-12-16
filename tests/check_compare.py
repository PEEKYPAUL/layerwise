"""Headless check of Compare: a teardropped hole shows as changed, a model against itself does not.

Compare needs the rtree package, which nothing else installs: it was missing from pyproject.toml until 16/12/2026
and no suite noticed.

Run:  python tests/check_compare.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from layerwise import compare                                           # noqa: E402
from layerwise.fix import build_candidate, options_for, targets_from    # noqa: E402
from layerwise.model import load_model                                  # noqa: E402
from layerwise.rules import ALL_RULES, PrinterProfile                   # noqa: E402

PART = Path(__file__).resolve().parent / "models" / "dfam_test_holes.step"


def main() -> int:
    if not PART.exists():
        print("The holes part is missing. Make it first: python tests/models/make_test_models.py")
        return 1
    profile = PrinterProfile()
    rule = next(r for r in ALL_RULES if r.id == "06")
    model = load_model(PART)
    before = rule.run(model, profile)
    target = next(t for t in targets_from({"06": before}) if t.kind == "horizontal hole")
    option = next(o for o in options_for(target, profile) if o.id == "teardrop")
    cand = build_candidate(model, target, option, option.defaults(), rule, profile, before)
    same = compare.diff(model.mesh, model.mesh)
    d = compare.diff(model.mesh, cand.model.mesh)
    checks = [("the fix builds", cand.ok), ("a model against itself: no change", not same.changed),
              ("the teardrop adds new surface", len(d.added) > 0), ("and takes some of the old away", len(d.removed) > 0),
              ("a teardrop removes material", d.volume_after < d.volume_before)]
    for what, ok in checks:
        print(f"  {'ok  ' if ok else 'FAIL'} {what}")
    print(f"  {d.summary()}")
    return 0 if all(ok for _w, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
