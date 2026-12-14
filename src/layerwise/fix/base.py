"""The fix framework: targets, options, parameters and candidates.

A Target is one fixable thing on the model (one hole, say) taken from a rule's finding: the rule records the
geometry it measured in `Finding.extra["fix"]`, and the wizard never re-derives it. A FixOption is one way to fix
that kind of target, with a few numbers the user can set. A Candidate is the result of trying one option: the
edited solid, a rebuilt LoadedModel for the preview, and the rule's own verdict on it.

Kernel work lives in the per-kind modules (holes.py, lips.py and the rest); this file knows nothing about OpenCascade.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, run_rule


@dataclass
class FixParam:
    key: str
    label: str
    value: float
    lo: float
    hi: float
    step: float
    suffix: str = " mm"
    decimals: int = 2


@dataclass
class FixOption:
    id: str
    label: str                                   # the tab text
    blurb: str                                   # one or two sentences under the tabs
    build: Callable                              # (model, target, params) -> TopoDS_Shape
    params: list[FixParam] = field(default_factory=list)
    recommended: bool = False
    note: str = ""                               # a caveat worth reading before applying
    fitted: bool = False                         # the defaults are worked out for this one target (a bridge's flat
                                                 # and angle from its own walls): never carried on to the next
    tries: int = 1                               # how many ways the option can be built (params["_try"] = 0, 1, ...):
                                                 # the next is tried when a result is a valid solid whose MESH has
                                                 # gained open edges (see build_candidate)
    bodies: bool = False                         # build() hands back NEW bodies to stand beside the part (a custom
                                                 # support), not the part edited: the part is left exactly as it is

    def defaults(self) -> dict[str, float]:
        return {p.key: p.value for p in self.params}

    def describe(self, params: dict[str, float]) -> str:
        """'Teardrop' or 'Oversize, 0.2 mm' for the change summary."""
        if not self.params:
            return self.label
        bits = [f"{p.label.lower()} {params.get(p.key, p.value):.{p.decimals}g}{p.suffix}" for p in self.params]
        return f"{self.label}, " + ", ".join(bits)


@dataclass
class Target:
    rule_id: str
    kind: str
    finding: Finding                             # the individual (uncollated) finding
    data: dict                                   # what the rule measured: Finding.extra["fix"]

    @property
    def key(self) -> tuple:
        """Stable across rebuilds: the fixes cut material away and never move the other holes."""
        c = np.round(np.asarray(self.data["center"], dtype=float), 1)
        return (self.rule_id, self.kind, tuple(float(v) for v in c))

    @property
    def title(self) -> str:
        return self.finding.title

    @property
    def where(self) -> str:
        c = np.asarray(self.data["center"], dtype=float)
        return f"({c[0]:.1f}, {c[1]:.1f}, {c[2]:.1f})"


@dataclass
class Candidate:
    target: Target
    option: FixOption
    params: dict[str, float]
    shape: object | None = None
    model: LoadedModel | None = None
    passes: bool | None = None                   # None when the solid could not be built
    verdict: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return self.model is not None


def _members(f: Finding) -> list[Finding]:
    members = f.extra.get("members")
    return list(members) if members else [f]


def targets_from(results: dict[str, RuleResult]) -> list[Target]:
    """Every flagged finding that carries fix geometry, rule by rule, in the order the panel lists them."""
    out: list[Target] = []
    for rid in sorted(results):
        res = results[rid]
        for f in res.findings:
            for m in _members(f):
                if m.severity > Severity.OK and "fix" in m.extra:
                    out.append(Target(rid, m.kind, m, m.extra["fix"]))
    return out


def count_flagged(result: RuleResult | None, kind: str) -> int:
    """How many individual findings of this kind the rule flags (amber or red)."""
    if result is None:
        return 0
    return sum(1 for f in result.findings for m in _members(f) if m.kind == kind and m.severity > Severity.OK)


def options_for(target: Target, profile: PrinterProfile) -> list[FixOption]:
    from layerwise.fix import bosses, drafts, fillets, holes
    if target.kind == "round boss on its side":
        return bosses.boss_options(target, profile)
    if target.kind == "horizontal hole":
        return holes.horizontal_hole_options(target, profile)
    if target.kind == "horizontal slot":
        return holes.slot_options(target, profile)
    if target.kind == "floating hole":
        return holes.floating_hole_options(target, profile)
    if target.kind in ("fillet under an overhang", "curved fillet"):
        return fillets.fillet_options(target, profile)
    if target.kind == "drafted wall":
        return drafts.draft_options(target, profile)
    if target.kind == "flared lip":
        from layerwise.fix import flares
        return flares.flare_options(target, profile)
    if target.kind == "lip":
        from layerwise.fix import lips
        return lips.lip_options(target, profile)
    if target.kind == "bridge":
        from layerwise.fix import bridges
        return bridges.bridge_options(target, profile)
    if target.kind == "off the plate":
        from layerwise.fix import plate
        return plate.plate_options(target, profile)
    if target.kind in ("cantilever", "unsupported ceiling"):
        from layerwise.fix import shelves
        return shelves.shelf_options(target, profile)
    return []


_PARALLEL = False


def kernel_parallel() -> None:
    """Let the kernel's booleans use every core (once per process). Measured on the trim, 14/12/2026: a join's
    fuse 3.1 s -> 2.4 s, a hard wedge 34 s -> 31 s. The result is the same solid either way."""
    global _PARALLEL
    if _PARALLEL:
        return
    _PARALLEL = True
    try:
        from OCP.BOPAlgo import BOPAlgo_Options
        (getattr(BOPAlgo_Options, "SetParallelMode_s", None) or BOPAlgo_Options.SetParallelMode)(True)
    except Exception:  # pragma: no cover (a kernel without the switch)
        pass


def build_candidate(model: LoadedModel, target: Target, option: FixOption, params: dict[str, float],
                    rule: Rule, profile: PrinterProfile, before: RuleResult | None) -> Candidate:
    """Try one option on the model's solid: build, validate, rebuild the model, re-run the one rule."""
    kernel_parallel()
    from dataclasses import replace
    from layerwise.model.step_loader import check_shape, compound_of, count_solids, solids_of
    cand = Candidate(target, option, dict(params))
    if model.shape is None:
        cand.error = "Only a model loaded from STEP can be fixed."
        cand.verdict = cand.error
        return cand
    if count_solids(model.shape) == 0:
        # a boolean on a skin has no material to work on; say so instead of "the edit left 0 solids"
        cand.error = ("This STEP file holds a surface skin, not a solid, so there is nothing to cut or fill. "
                      "Re-export the part from CAD as a solid body.")
        cand.verdict = cand.error
        return cand
    from layerwise.fix.clearance import Blocked
    try:
        # A fuse can hand back a valid solid whose mesh has a crack in it: the tool's side cut a narrow face of
        # the part into a sliver the mesher cannot close (the trim's fourth join, 11/12/2026: five open edges on
        # the wall beside it). The solid is right and the STL is not. An option that can be built more than one
        # way says so (`tries`), and the first way that adds no open edge is taken; failing that, the way that
        # adds fewest.
        # A model can hold more than one solid: the part, and the support bodies an earlier fix stood beside it
        # (or the file came with several). A fix that edits works on the one solid its target is on, and the rest
        # are put back beside the result untouched; a fix that adds bodies leaves every solid as it is.
        solids = solids_of(model.shape)
        mine = _owner(model, target, solids) if len(solids) > 1 and not option.bodies else 0
        work = model
        if len(solids) > 1 and not option.bodies:
            model.brep_face(0)                             # the face list of the whole model: the indices stay true
            work = replace(model, shape=solids[mine])
        best = None
        for attempt in range(max(1, option.tries)):
            try:
                shape = option.build(work, target, {**params, "_try": attempt} if option.tries > 1 else params)
                valid, n_solids = check_shape(shape)
                if not valid:
                    raise ValueError("the kernel reports the edited solid as invalid")
                added = None
                if option.bodies:
                    if n_solids < 1:
                        raise ValueError("the option built nothing")
                    added = solids_of(shape)
                    shape = compound_of(solids + added)
                elif n_solids != 1:
                    raise ValueError(f"the edit left {n_solids} solids instead of one")
                elif len(solids) > 1:
                    shape = compound_of(solids[:mine] + solids_of(shape) + solids[mine + 1:])
                note = f"{option.describe(params)} applied to {target.title}"
                # new bodies beside a part that has not changed: only they are meshed
                new = model.with_bodies(shape, added, note) if added else model.rebuild_from_shape(shape, note)
            except Exception:
                if best is None:
                    raise
                continue
            cracks = open_edges(new.mesh) - open_edges(model.mesh) if option.tries > 1 else 0
            if best is None or cracks < best[2]:
                best = (shape, new, cracks)
            if cracks <= 0:
                break
        shape, new, _ = best
    except Blocked as exc:
        cand.error = str(exc)
        cand.verdict = str(exc)                    # the fix would cover a feature behind it: left for support
        return cand
    except Exception as exc:
        cand.error = str(exc) or exc.__class__.__name__
        cand.verdict = f"The kernel could not build this option here ({cand.error})."
        return cand
    cand.shape = shape
    cand.model = new
    try:
        after = run_rule(rule, new, profile)
    except Exception as exc:
        cand.passes = None
        cand.verdict = f"Built, but check {rule.id} failed to run on it ({exc})."
        return cand
    # Judge THIS hole, not the count: find the flagged finding of the same kind at the same place, if any
    # ("where" marks a finding that is flagged but is not a target itself: a bridge left amber by its corners)
    still = [m for f in after.findings for m in _members(f)
             if m.kind == target.kind and m.severity > Severity.OK and ("fix" in m.extra or "where" in m.extra)
             and same_place(target, m.extra.get("fix") or m.extra["where"])]
    cand.passes = not still
    if cand.passes:
        cand.verdict = f"Clears this on check {rule.id}."
    else:
        sev = max(m.severity for m in still)
        word = "red" if sev == Severity.FAIL else "amber"
        cand.verdict = f"Check {rule.id} still flags it ({word})."
    return cand


def _owner(model: LoadedModel, target: Target, solids: list) -> int:
    """Which of the model's solids the target is on: the one that holds its face, else the biggest (the part,
    not a support body beside it)."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    ids = [target.data["face"]] if "face" in target.data else list(target.data.get("faces", []))[:1]
    face = model.brep_face(int(ids[0])) if ids else None
    if face is not None:
        for i, solid in enumerate(solids):
            ex = TopExp_Explorer(solid, TopAbs_FACE)
            while ex.More():
                if ex.Current().IsSame(face):
                    return i
                ex.Next()
    volume = []
    for solid in solids:
        props = GProp_GProps()
        (getattr(BRepGProp, "VolumeProperties_s", None) or BRepGProp.VolumeProperties)(solid, props)
        volume.append(abs(float(props.Mass())))
    return int(np.argmax(volume))


def open_edges(mesh) -> int:
    """Mesh edges with a triangle on one side only: none on a closed mesh. (A count, because a customer's file
    can arrive with a gap of its own; what matters is that a fix adds none.)"""
    _, counts = np.unique(mesh.edges_sorted, axis=0, return_counts=True)
    return int((counts == 1).sum())


def same_place(target: Target, data: dict) -> bool:
    """Does a finding's fix geometry describe the same hole as the target (after the solid was edited)?"""
    a = np.asarray(target.data["center"], dtype=float)
    b = np.asarray(data["center"], dtype=float)
    if target.kind in ("horizontal hole", "horizontal slot", "round boss on its side"):
        ax_a = np.asarray(target.data["axis"], dtype=float)
        ax_b = np.asarray(data["axis"], dtype=float)
        if abs(float(ax_a @ ax_b)) < 0.98:
            return False
        off = b - a
        perp = off - float(off @ ax_a) * ax_a                     # distance between the two axes
        along = abs(float(off @ ax_a))                              # how far apart along the axis
        reach = (float(target.data.get("length", 0)) + float(data.get("length", 0))) / 2.0 + 1.0
        return float(np.linalg.norm(perp)) <= max(float(target.data["radius"]), 0.5) and along <= reach
    if target.kind == "bridge" and "axis" in target.data:
        # What is left of a bridge after its corners is the flat between them, centred between the WALLS: a
        # millimetre off the old centre when one end had a fillet and the other did not. Anything flagged along
        # the same strip, between the same two walls, is this bridge (the housing, 10/12/2026: the leftover
        # counted as cleared, came back as a new target, and the same corner was fused onto itself).
        d = target.data
        off = b - np.asarray(d["origin"], dtype=float)
        t = float(off @ np.asarray(d["axis"], dtype=float))
        w = float(off @ np.asarray(d["across"], dtype=float))
        return (float(d["t_lo"]) - 0.5 <= t <= float(d["t_hi"]) + 0.5 and float(d["w_lo"]) - 0.5 <= w <= float(d["w_hi"]) + 0.5
                and abs(float(b[2]) - float(d["z"])) <= 1.0)
    if target.kind in ("fillet under an overhang", "curved fillet"):
        # A replacement fillet sits in the same corner, within the old fillet's radius of the old centroid
        return float(np.linalg.norm(b - a)) <= float(target.data["radius"]) + 1.0
    if target.kind == "drafted wall":
        # The same wall faces the same way and its centroid moves by at most the draft offset
        n_a = np.asarray(target.data["normal"], dtype=float)
        n_b = np.asarray(data["normal"], dtype=float)
        height = float(target.data["z_hi"]) - float(target.data["z_lo"])
        reach = height * np.tan(np.radians(float(target.data["deg"]))) + 1.0
        return float(n_a @ n_b) > 0.95 and float(np.linalg.norm(b - a)) <= reach
    return float(np.linalg.norm(b[:2] - a[:2])) <= 0.5 and abs(float(b[2] - a[2])) <= 1.0
