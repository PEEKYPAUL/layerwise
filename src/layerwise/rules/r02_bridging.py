"""Rule 02: bridging, anchored both ends.

Every flat underside (overhang angle 80 degrees or more, not on the plate) is a ceiling. We walk
its boundary: an edge where the neighbouring surface goes DOWN has material under it (an anchor),
an edge where it goes up is a free edge. A ceiling anchored at both ends along some direction is a
bridge and its free span decides the verdict; one anchored side is a cantilever and fails; no
anchors is an island and fails.
"""
from __future__ import annotations

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, worst_of
from layerwise.rules.geometry import ceilings


class BridgingRule(Rule):
    id = "02"
    title = "Bridging - anchored both ends"
    short = "Finds flat undersides, measures the span, and checks both ends are anchored."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        cats = np.full(len(model.mesh.faces), int(Severity.NEUTRAL), dtype=np.int8)
        findings: list[Finding] = []
        n_bridge = n_fail = 0
        for c in ceilings(model):
            lines = c.anchored if len(c.anchored) else None
            if c.kind == "bridge":
                n_bridge += 1
                span = c.span or 0.0
                if span <= profile.bridge_ok_mm:
                    sev = Severity.OK
                    verdict = "Bridges cleanly."
                elif span <= profile.bridge_limit_mm:
                    sev = Severity.WARN
                    verdict = ("Long for a bridge: expect some sag and stringing on the underside. "
                               "Split it with a rib, lower the span, or orient it so the gap runs the short way.")
                else:
                    sev = Severity.FAIL
                    verdict = "Too long to bridge: it will droop or fall. Add a support, a rib, or re-orient."
                title = f"Bridge {span:.0f} mm, anchored both ends"
                detail = f"{c.area:.0f} mm² ceiling at Z {c.z:.1f}. Limits {profile.bridge_ok_mm:.0f} / {profile.bridge_limit_mm:.0f} mm. {verdict}"
                # draw the span through the centroid along the bridging direction
                if c.axis is not None:
                    ax3 = np.array([c.axis[0], c.axis[1], 0.0])
                    seg = np.array([[c.centroid - ax3 * span / 2, c.centroid + ax3 * span / 2]])
                    lines = np.vstack([lines, seg]) if lines is not None else seg
            elif c.kind == "cantilever":
                n_fail += 1
                sev = Severity.FAIL
                pts = model.mesh.vertices[np.unique(model.mesh.faces[c.tris])][:, :2]
                reach = float(np.ptp(pts, axis=0).max())
                title = f"Cantilever {reach:.0f} mm, anchored one side only"
                detail = (f"{c.area:.0f} mm² ceiling at Z {c.z:.1f} has material under one edge and nothing to pull "
                          f"the line taut against on the other. It will fall. Anchor the far end, chamfer it back to "
                          f"45°, or support it (rule 08).")
            else:
                n_fail += 1
                sev = Severity.FAIL
                title = "Unsupported ceiling"
                detail = f"{c.area:.0f} mm² flat underside at Z {c.z:.1f} with no anchored edge at all. It needs support."
            cats[c.tris] = int(sev)
            findings.append(Finding(sev, title, detail, centroid=c.centroid, triangles=c.tris, lines=lines, area_mm2=c.area))

        worst = worst_of(cats)
        if not findings:
            summary = "No flat undersides above the plate. Nothing to bridge."
        else:
            summary = f"{n_bridge} bridge(s), {n_fail} unanchored ceiling(s). Clean to {profile.bridge_ok_mm:.0f} mm, rough to {profile.bridge_limit_mm:.0f} mm."
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst)
