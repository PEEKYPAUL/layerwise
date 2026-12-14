"""Rule framework: a PrinterProfile in, a RuleResult (per-triangle categories + findings) out."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum

import numpy as np

from layerwise.model import LoadedModel


class Severity(IntEnum):
    SUPPORT = -2   # an underside that needs support whatever this rule says: checks 02 and 08 own it (grey)
    NEUTRAL = -1   # not relevant to this rule (e.g. upward faces for the overhang rule)
    OK = 0
    WARN = 1
    FAIL = 2


@dataclass
class PrinterProfile:
    name: str = "Generic 0.4 mm"
    nozzle_mm: float = 0.4
    layer_height_mm: float = 0.2
    line_width_mm: float = 0.45
    bed_x_mm: float = 250.0
    bed_y_mm: float = 250.0
    bed_z_mm: float = 250.0
    # Bridging: a clean bridge up to bridge_ok_mm, rough up to bridge_limit_mm, fails beyond. Paul, 10/12/2026, on
    # the filter housing: aim for 20 mm (green), anything up to 40 mm is amber, 60 mm is red. It was 20 / 50.
    bridge_ok_mm: float = 20.0
    bridge_limit_mm: float = 40.0
    # Horizontal holes: below this diameter the crown sag is tolerable (amber), above it fails
    hole_ok_mm: float = 8.0

    @property
    def layer_label(self) -> str:
        return f"{self.layer_height_mm:g} mm"


@dataclass
class Finding:
    """One thing to tell the user, anchored to a place on the model.

    Findings that share a `kind` and a severity are collated into one entry when a result is built (Paul,
    21/10/2026: a ring with 42 drafted walls listed the same warning 42 times, in the panel and over pages of
    the report). `value` is the measurement that differs between them; `group` and `advice` are the collated
    entry's title and detail, format strings over {n}, {lo}, {hi} (of value), {area} (mm² in all) and {total}
    (sum of value). A finding with no kind is always listed on its own."""
    severity: Severity
    title: str
    detail: str
    centroid: np.ndarray | None = None          # where to fly the camera
    triangles: np.ndarray | None = None         # indices into mesh.faces, outlined when selected
    lines: np.ndarray | None = None             # (n, 2, 3) extra segments drawn when selected
    area_mm2: float = 0.0
    extra: dict = field(default_factory=dict)   # e.g. {"rotation": 4x4} for orientation suggestions
    kind: str = ""
    value: float = float("nan")
    group: str = ""
    advice: str = ""


def collate(findings: list[Finding]) -> list[Finding]:
    """Fold every run of two or more findings of one kind and severity into a single entry that owns all
    their triangles and lines, sits where the first of them sat, and carries the count and the range."""
    groups: dict[tuple[str, int], list[Finding]] = {}
    for f in findings:
        if f.kind and "members" not in f.extra:
            groups.setdefault((f.kind, int(f.severity)), []).append(f)
    if not any(len(g) > 1 for g in groups.values()):
        return list(findings)
    out: list[Finding] = []
    done: set[tuple[str, int]] = set()
    for f in findings:
        key = (f.kind, int(f.severity))
        members = groups.get(key) if f.kind else None
        if not members or len(members) < 2:
            out.append(f)
        elif key not in done:
            done.add(key)
            out.append(_collated(members))
    return out


def _same_range(text: str) -> str:
    """'5.5° to 5.5° off vertical' reads as 'all 5.5° off vertical' once the range has collapsed."""
    import re
    return re.sub(r"(?<![\w.])(\S+) to \1(?![\w.])", r"all \1", text)


def _collated(members: list[Finding]) -> Finding:
    first = members[0]
    values = [m.value for m in members if m.value == m.value]
    n = len(members)
    fields = {"n": n, "lo": min(values) if values else float("nan"), "hi": max(values) if values else float("nan"),
              "area": float(sum(m.area_mm2 for m in members)), "total": float(sum(values))}
    title = _same_range((first.group or f"{n} x {first.kind}").format(**fields))
    detail = _same_range((first.advice or first.detail).format(**fields))
    tris = [m.triangles for m in members if m.triangles is not None and len(m.triangles)]
    lines = [m.lines for m in members if m.lines is not None and len(m.lines)]
    cents = [(m.centroid, max(m.area_mm2, 1e-9)) for m in members if m.centroid is not None]
    centroid = None
    if cents:
        w = np.array([a for _, a in cents])
        centroid = (np.array([c for c, _ in cents]) * w[:, None]).sum(axis=0) / w.sum()
    return Finding(first.severity, title, detail, centroid=centroid,
                   triangles=np.concatenate(tris) if tris else None,
                   lines=np.vstack(lines) if lines else None,
                   area_mm2=fields["area"], kind=first.kind, value=fields["lo"],
                   extra={"members": members, "n": n, "lo": fields["lo"], "hi": fields["hi"]})


@dataclass
class RuleResult:
    rule_id: str
    summary: str
    categories: np.ndarray | None = None        # per triangle Severity, len == n_faces
    findings: list[Finding] = field(default_factory=list)
    worst: Severity = Severity.OK
    extra: dict = field(default_factory=dict)   # rule-specific numbers for the panel

    def __post_init__(self) -> None:
        # Every producer of a result (the rules, the combined view) gets the collation for free
        self.findings = collate(self.findings)

    @property
    def counts(self) -> dict[Severity, int]:
        if self.categories is None:
            return {}
        return {s: int(np.sum(self.categories == s)) for s in Severity}


class Rule:
    """Subclass per cheat-sheet rule. Keep `run` pure: no Qt, no I/O."""
    id: str = "00"
    title: str = "Unnamed rule"
    short: str = ""            # one-line description for the panel tooltip
    implemented: bool = False

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        return RuleResult(rule_id=self.id, summary="Not implemented yet")


def worst_of(cats: np.ndarray) -> Severity:
    if cats is None or len(cats) == 0:
        return Severity.OK
    m = int(cats.max())
    return Severity(m) if m >= 0 else Severity.OK


def result_key(rule_id: str, profile: "PrinterProfile") -> tuple:
    from dataclasses import astuple
    return ("result", rule_id, astuple(profile))


def run_rule(rule: "Rule", model: LoadedModel, profile: "PrinterProfile") -> "RuleResult":
    """The check's result for this model at these settings, run once and kept on the model.

    A model does not change (a fix or a turn makes a new one, or empties the cache), and the same check was being
    run on the same model again and again: the fix engine for its verdict, the window after Apply, the wizard to
    rebuild its queue straight after that, and check 08 running 01, 02 and 03 inside itself."""
    key = result_key(rule.id, profile)
    if key not in model.cache:
        model.cache[key] = rule.run(model, profile)
    return model.cache[key]


def connected_regions(model: LoadedModel, mask: np.ndarray, edge_ok: np.ndarray | None = None) -> list[np.ndarray]:
    """Split the triangles where `mask` is True into edge-connected regions, largest area first.

    `edge_ok`, when given, is a boolean per face_adjacency row that additionally has to hold for
    two neighbours to be joined (used to stop planar patches merging with curved ones).
    """
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return []
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    adj = model.mesh.face_adjacency
    keep = mask[adj[:, 0]] & mask[adj[:, 1]]
    if edge_ok is not None:
        keep &= edge_ok
    n = len(model.mesh.faces)
    rows, cols = adj[keep, 0], adj[keep, 1]
    g = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n))
    _, labels = connected_components(g, directed=False)
    lab = labels[idx]
    order = np.argsort(lab, kind="stable")
    idx_sorted, lab_sorted = idx[order], lab[order]
    cuts = np.flatnonzero(np.diff(lab_sorted)) + 1
    comps = np.split(idx_sorted, cuts)
    areas = model.mesh.area_faces
    comps.sort(key=lambda c: -float(areas[c].sum()))
    return comps


def region_centroid(model: LoadedModel, tris: np.ndarray) -> np.ndarray:
    a = model.mesh.area_faces[tris]
    return (model.mesh.triangles_center[tris] * a[:, None]).sum(axis=0) / max(float(a.sum()), 1e-12)
