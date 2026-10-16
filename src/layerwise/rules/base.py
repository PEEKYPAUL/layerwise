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
    triangles: np.ndarray | None = None         # indices into mesh.faces
    area_mm2: float = 0.0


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


def connected_regions(model: LoadedModel, mask: np.ndarray) -> list[np.ndarray]:
    """Split the triangles where `mask` is True into edge-connected regions, largest first."""
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return []
    import networkx as nx
    adj = model.mesh.face_adjacency
    keep = mask[adj[:, 0]] & mask[adj[:, 1]]
    g = nx.Graph()
    g.add_nodes_from(idx.tolist())
    g.add_edges_from(adj[keep].tolist())
    comps = [np.fromiter(c, dtype=np.int64) for c in nx.connected_components(g)]
    areas = model.mesh.area_faces
    comps.sort(key=lambda c: -float(areas[c].sum()))
    return comps
