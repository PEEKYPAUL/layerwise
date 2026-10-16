"""Rule framework: a PrinterProfile in, a RuleResult (per-triangle categories + findings) out."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum

import numpy as np

from layerwise.model import LoadedModel


class Severity(IntEnum):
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
    # Bridging: a clean bridge up to bridge_ok_mm, rough up to bridge_limit_mm, fails beyond
    bridge_ok_mm: float = 20.0
    bridge_limit_mm: float = 50.0
    # Horizontal holes: below this diameter the crown sag is tolerable (amber), above it fails
    hole_ok_mm: float = 8.0

    @property
    def layer_label(self) -> str:
        return f"{self.layer_height_mm:g} mm"


@dataclass
class Finding:
    """One thing to tell the user, anchored to a place on the model."""
    severity: Severity
    title: str
    detail: str
    centroid: np.ndarray | None = None          # where to fly the camera
    triangles: np.ndarray | None = None         # indices into mesh.faces, outlined when selected
    lines: np.ndarray | None = None             # (n, 2, 3) extra segments drawn when selected
    area_mm2: float = 0.0
    extra: dict = field(default_factory=dict)   # e.g. {"rotation": 4x4} for orientation suggestions


@dataclass
class RuleResult:
    rule_id: str
    summary: str
    categories: np.ndarray | None = None        # per triangle Severity, len == n_faces
    findings: list[Finding] = field(default_factory=list)
    worst: Severity = Severity.OK
    extra: dict = field(default_factory=dict)   # rule-specific numbers for the panel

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
