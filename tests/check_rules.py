"""Headless rule check: load every test model, run every implemented rule, print the findings.

It proves that every part loads and no rule falls over; what the rules say is for reading (the expected verdicts are
checked by check_fix and check_rotations). It fails when there are no parts to run over.

Run:  python tests/check_rules.py [model-name-substring] [--layer 0.2] [--geometry] [-v]
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from layerwise.model import load_model                                  # noqa: E402
from layerwise.rules import ALL_RULES, PrinterProfile                   # noqa: E402
from layerwise.rules import geometry as G                               # noqa: E402

MODELS = Path(__file__).resolve().parent / "models"


def main() -> int:
    argv = sys.argv[1:]
    layer = 0.2
    if "--layer" in argv:
        i = argv.index("--layer")
        layer = float(argv[i + 1])
        del argv[i:i + 2]
    args = [a for a in argv if not a.startswith("-")]
    show_geo = "--geometry" in sys.argv
    profile = PrinterProfile(layer_height_mm=layer)
    files = sorted(p for p in MODELS.iterdir() if p.suffix.lower() in (".stl", ".step", ".stp", ".obj", ".3mf"))
    if args:
        files = [f for f in files if any(a in f.name for a in args)]
    if not files:
        print("No test parts" + (f" matching {' '.join(args)}" if args else "") + ". Make them first: python tests/models/make_test_models.py")
        return 1
    for f in files:
        t0 = time.perf_counter()
        m = load_model(f)
        print(f"\n=== {m.describe().replace(chr(10), '  |  ')}  ({time.perf_counter() - t0:.2f}s load)")
        if show_geo:
            for c in G.ceilings(m):
                print(f"  ceiling z={c.z:.1f} area={c.area:.0f} kind={c.kind} span={c.span} anchored={len(c.anchored)} free={len(c.free)}")
            for c in G.cylinders(m):
                print(f"  cylinder d={c.diameter:.2f} len={c.length:.1f} axis={c.axis.round(2)} concave={c.concave} "
                      f"cov={c.coverage_deg:.0f} horiz={c.horizontal} vert={c.vertical} hole={c.is_hole} src={c.source} tris={len(c.tris)}")
        for rule in ALL_RULES:
            if not rule.implemented:
                continue
            t1 = time.perf_counter()
            r = rule.run(m, profile)
            print(f"  [{rule.id}] {r.worst.name:4s} {r.summary}  ({time.perf_counter() - t1:.2f}s)")
            for fd in r.findings:
                print(f"       - {fd.severity.name:4s} {fd.title}")
                if "-v" in sys.argv:
                    print(f"              {fd.detail}")
    print(f"\n{len(files)} parts, every rule ran.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
