"""Training mode: one customer STEP through Scan and fix, headless, with every option tried on every target.

Paul hands over a part the wizard struggles with (11/12/2026, "training mode"); this prints what the wizard would
show for it, target by target: the finding, each option, whether the kernel built it, the verdict and the time.
The refusals are the work list. The part itself never goes in the repo: pass its path.

Every option is built through the fix engine, the worker process the window itself uses, so each try starts from
the solid as the window holds it. That matters: a failed kernel operation can leave the solid it was tried on
altered (the draft and defeaturing operations raise tolerances on the faces they share with it), and with every
try run in this one process the two drafted walls of the first part, tried and refused, made six good wedges refuse
after them. The window never sees that, and neither does this. --inline builds in this process instead (needed
for --trace).

Run:  python tools/train_part.py <part.step> [--kind "drafted wall"] [--only N] [--trace] [--apply] [--out f.step]
      --kind    only targets of this kind          --only N   only target number N (as numbered in the list)
      --trace   print the traceback of a refusal   --apply    then apply the recommended option to every target in
      --inline  build in this process                         turn, as Apply to all would, and re-check the result
      --out     with --apply: write the result to this STEP file
      --prefer  with --apply: take this option (its id, "join" say) wherever it is offered, else the recommended one
"""
from __future__ import annotations

import sys
import time
import traceback
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from layerwise.fix import build_candidate, options_for, targets_from                    # noqa: E402
from layerwise.fix.base import same_place                                               # noqa: E402
from layerwise.model import load_model                                                  # noqa: E402
from layerwise.rules import ALL_RULES, PrinterProfile                                   # noqa: E402

RULES = {r.id: r for r in ALL_RULES}
WIZARD = ("01", "02", "03", "05", "06", "07")


def arg(flag: str) -> str | None:
    return sys.argv[sys.argv.index(flag) + 1] if flag in sys.argv else None


def run(model, profile):
    return {rid: RULES[rid].run(model, profile) for rid in WIZARD}


ENGINE = None


def candidate(model, t, opt, profile, results):
    """One option on one target, the way the window builds it (or in this process with --inline / --trace)."""
    global ENGINE
    if "--inline" in sys.argv or "--trace" in sys.argv:
        return build_candidate(model, t, opt, opt.defaults(), RULES[t.rule_id], profile, results[t.rule_id])
    if ENGINE is None:
        from layerwise.fix.engine import FixEngine
        ENGINE = FixEngine()
    return ENGINE.run(model, t, opt, opt.defaults(), t.rule_id, profile)


def open_edges(model) -> int:
    """Mesh edges with a triangle on one side only: 0 on a closed mesh. (A count, because a customer file can
    arrive with a gap of its own; what matters is that a fix adds none.)"""
    import numpy as np
    _, counts = np.unique(model.mesh.edges_sorted, axis=0, return_counts=True)
    return int((counts == 1).sum())


def main() -> None:
    paths = [a for a in sys.argv[1:] if a.lower().endswith((".stp", ".step")) and a != arg("--out")]
    if not paths:
        sys.exit(__doc__)
    profile = PrinterProfile(layer_height_mm=0.2)
    t0 = time.perf_counter()
    m = load_model(Path(paths[0]))
    lo, hi = m.mesh.bounds
    print(f"== {Path(paths[0]).name}: {len(m.mesh.faces)} triangles, {hi[0] - lo[0]:.1f} x {hi[1] - lo[1]:.1f} x "
          f"{hi[2] - lo[2]:.1f} mm, watertight {m.mesh.is_watertight}, loaded in {time.perf_counter() - t0:.1f}s")
    for note in getattr(m, "notes", []) or []:
        print(f"   note: {note}")
    t0 = time.perf_counter()
    results = run(m, profile)
    print(f"   checks {', '.join(WIZARD)} in {time.perf_counter() - t0:.1f}s")
    for rid, r in results.items():
        print(f"   [{rid}] {r.worst.name:4s} {r.summary}")
    targets = targets_from(results)
    print(f"== {len(targets)} target(s): " + ", ".join(f"{n} x {k}" for k, n in Counter(t.kind for t in targets).items()))

    kind, only = arg("--kind"), arg("--only")
    tally: Counter = Counter()
    refused: list[str] = []
    for i, t in enumerate(targets, 1):
        if (kind and t.kind != kind) or (only and i != int(only)):
            continue
        print(f"-- {i}. [{t.rule_id}] {t.kind}: {t.title} at {t.where}")
        for opt in options_for(t, profile):
            t0 = time.perf_counter()
            c = candidate(m, t, opt, profile, results)
            dt = time.perf_counter() - t0
            state = "built " if c.ok else "REFUSED"
            tally[(t.kind, opt.id, c.ok)] += 1
            print(f"     {state} {opt.label + (' *' if opt.recommended else ''):24s} {dt:5.1f}s  {c.verdict}")
            if not c.ok:
                refused.append(f"{i}. {t.kind} / {opt.id}: {c.error}")
                if "--trace" in sys.argv:
                    try:
                        opt.build(m, t, opt.defaults())
                    except Exception:
                        traceback.print_exc(file=sys.stdout)
    print("== by kind and option (built / refused)")
    for (k, o) in sorted({(k, o) for (k, o, _) in tally}):
        print(f"   {k:28s} {o:16s} {tally[(k, o, True)]:3d} / {tally[(k, o, False)]:3d}")
    print(f"== {len(refused)} refusal(s)")
    for line in refused:
        print("   " + line)

    if "--apply" in sys.argv:
        print("== apply the recommended option to every target in turn")
        cur, n, dealt = m, 0, []
        for _ in range(400):
            res = run(cur, profile)
            todo = [t for t in targets_from(res)
                    if not any(s.rule_id == t.rule_id and s.kind == t.kind and same_place(s, t.data) for s in dealt)]
            if not todo:
                break
            t = todo[0]
            opts = options_for(t, profile)
            opt = (next((o for o in opts if o.id == arg("--prefer")), None)
                   or next((o for o in opts if o.recommended), None))
            if opt is None:
                dealt.append(t)
                continue
            c = candidate(cur, t, opt, profile, res)
            print(f"   {'applied' if c.ok else 'LEFT   '} {t.kind}: {t.title} at {t.where}: {c.verdict}", flush=True)
            if c.ok:
                cur, n = c.model, n + 1
            if not c.ok or not c.passes:
                dealt.append(t)
        print(f"== {n} applied, {len(dealt)} left or still flagged; open mesh edges {open_edges(m)} before, "
              f"{open_edges(cur)} after")
        for rid, r in run(cur, profile).items():
            print(f"   [{rid}] {r.worst.name:4s} {r.summary}")
        if arg("--out"):
            cur.export_step(Path(arg("--out")))
            print(f"   written to {arg('--out')}")
    if ENGINE is not None:
        ENGINE.shutdown()


if __name__ == "__main__":
    main()
