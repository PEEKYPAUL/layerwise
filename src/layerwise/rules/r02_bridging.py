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

LIP_MM = 2.0        # a cantilever hanging out less than this is a lip that droops, not a shelf that falls


class BridgingRule(Rule):
    id = "02"
    title = "Bridging"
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
                    verdict = "Long for a bridge: expect sag. Shorten it, add a rib, or turn it the short way."
                else:
                    sev = Severity.FAIL
                    verdict = "Too long to bridge: it will fall. Support it, add a rib, or re-orient."
                if c.corner:
                    title = f"Corner bridge {span:.0f} mm"
                    detail = (f"{c.area:.0f} mm² at Z {c.z:.1f}, anchored on two edges that meet; its far point is "
                              f"{c.reach:.1f} mm out. {verdict}")
                    kind, value = "corner bridge", span
                    group = "{n} corner bridges, {lo:.0f} to {hi:.0f} mm"
                    advice = f"{{area:.0f}} mm² in {{n}} places, each anchored on two edges that meet. {verdict}"
                else:
                    title = f"Bridge {span:.0f} mm, anchored both ends"
                    detail = f"{c.area:.0f} mm² at Z {c.z:.1f}. {verdict}"
                    kind, value = "bridge", span
                    group = "{n} bridges, {lo:.0f} to {hi:.0f} mm, anchored both ends"
                    advice = f"{{area:.0f}} mm² in {{n}} places. {verdict}"
                # draw the span through the centroid along the bridging direction
                if c.axis is not None:
                    ax3 = np.array([c.axis[0], c.axis[1], 0.0])
                    seg = np.array([[c.centroid - ax3 * span / 2, c.centroid + ax3 * span / 2]])
                    lines = np.vstack([lines, seg]) if lines is not None else seg
            elif c.kind == "cantilever" and c.reach < LIP_MM:
                # a lip a line or two wide: the edge droops a little, it does not fall
                sev = Severity.WARN
                reach = c.reach
                title = f"Short lip {reach:.1f} mm"
                detail = f"{c.area:.0f} mm² hangs {reach:.1f} mm out, a line or two. The edge droops a little, nothing falls."
                kind, value = "short lip", reach
                group = "{n} short lips, {lo:.1f} to {hi:.1f} mm"
                advice = "{area:.0f} mm² in {n} places hangs a line or two out. The edges droop a little, nothing falls."
            elif c.kind == "cantilever":
                n_fail += 1
                sev = Severity.FAIL
                reach = c.reach                      # how far the ceiling hangs out from its anchored edge
                title = f"Cantilever {reach:.0f} mm, anchored one side only"
                detail = (f"{c.area:.0f} mm² hangs {reach:.0f} mm out with nothing under the far end. It will fall. "
                          f"Anchor the far end, chamfer it to 45°, or support it.")
                kind, value = "cantilever", reach
                group = "{n} cantilevers, {lo:.0f} to {hi:.0f} mm, anchored one side only"
                advice = ("{area:.0f} mm² in {n} places hangs out with nothing under the far end. They will fall. "
                          "Anchor the far ends, chamfer them to 45°, or support them.")
            else:
                n_fail += 1
                sev = Severity.FAIL
                title = "Unsupported ceiling"
                detail = f"{c.area:.0f} mm² at Z {c.z:.1f} with nothing under any edge. It needs support."
                kind, value = "unsupported ceiling", c.area
                group = "{n} unsupported ceilings, {lo:.0f} to {hi:.0f} mm²"
                advice = "{area:.0f} mm² in {n} places with nothing under any edge. They need support."
            cats[c.tris] = int(sev)
            findings.append(Finding(sev, title, detail, centroid=c.centroid, triangles=c.tris, lines=lines, area_mm2=c.area,
                                    kind=kind, value=float(value), group=group, advice=advice))

        worst = worst_of(cats)
        if not findings:
            summary = "No flat undersides above the plate. Nothing to bridge."
        else:
            n_lip = sum(1 for f in findings if f.kind == "short lip")
            summary = (f"{n_bridge} bridge(s), {n_fail} unanchored ceiling(s)"
                       + (f", {n_lip} short lip(s)" if n_lip else "")
                       + f". Clean to {profile.bridge_ok_mm:.0f} mm, rough to {profile.bridge_limit_mm:.0f} mm.")
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst)
