"""Rule 07: recessed holes, two 0.2 mm steps.

A counterbore that opens downwards leaves a flat ring (the shoulder) hanging over the smaller hole.
That ring is a bridge across a circle, so the hole above lands on sagging lines: a FAIL until the
model is fixed. The fix is in the model: bridge the counterbore with one 0.2 mm layer across one
way, then a second 0.2 mm layer across the other way, so the hole starts on solid material. Zero
support.

Detection: a flat ceiling whose boundary touches a vertical round hole.
"""
from __future__ import annotations

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, worst_of
from layerwise.rules.geometry import ceilings, cylinders


class CounterboreRule(Rule):
    id = "07"
    title = "Recessed holes - two 0.2 mm steps"
    short = "Flat ceilings over a hole; model the two-step bridge so the hole lands on solid layers."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        mesh = model.mesh
        cats = np.full(len(mesh.faces), int(Severity.NEUTRAL), dtype=np.int8)
        findings: list[Finding] = []
        holes = [c for c in cylinders(model) if c.is_hole and c.vertical]
        if not holes:
            return RuleResult(self.id, "No vertical holes, so no counterbores to check.", cats, [], Severity.OK)
        owner = np.full(len(mesh.faces), -1, dtype=np.int64)
        for i, c in enumerate(holes):
            owner[c.tris] = i
        adj = mesh.face_adjacency
        for cl in ceilings(model):
            inset = np.zeros(len(mesh.faces), dtype=bool)
            inset[cl.tris] = True
            rows = inset[adj[:, 0]] ^ inset[adj[:, 1]]
            others = np.where(inset[adj[rows, 0]], adj[rows, 1], adj[rows, 0])
            touched = np.unique(owner[others])
            touched = touched[touched >= 0]
            if len(touched) == 0:
                continue
            attached = [holes[i] for i in touched]
            # the small hole continues above the shoulder, the bore (if recognised) sits below it
            above = [h for h in attached if h.center[2] > cl.z]
            below = [h for h in attached if h.center[2] <= cl.z]
            small = min(above, key=lambda h: h.radius) if above else min(attached, key=lambda h: h.radius)
            bore = max(below, key=lambda h: h.radius) if below else None
            lh = profile.layer_height_mm
            bore_txt = f"Ø{bore.diameter:.1f} x {bore.length:.1f} mm deep counterbore" if bore else "recess"
            cats[cl.tris] = int(Severity.FAIL)
            findings.append(Finding(
                Severity.FAIL,
                f"Counterbore shoulder over a Ø{small.diameter:.1f} hole",
                f"The {bore_txt} opens downwards, so its {cl.area:.0f} mm² shoulder at Z {cl.z:.1f} is a circular bridge and the "
                f"Ø{small.diameter:.1f} hole above it starts on sagging lines. Model two steps: a {lh:g} mm layer bridging one way "
                f"leaving a slot the width of the hole, then a {lh:g} mm layer bridging the other way leaving a square, and the "
                f"round hole lands on solid layers. Zero support. (Or print it the other way up.)",
                centroid=cl.centroid, triangles=np.concatenate([cl.tris, small.tris]), area_mm2=cl.area,
                kind="counterbore shoulder", value=float(small.diameter),
                group="{n} counterbore shoulders, over Ø{lo:.1f} to Ø{hi:.1f} holes",
                advice=(f"Their counterbores open downwards, so each shoulder ({{area:.0f}} mm² in all) is a circular bridge and the "
                        f"hole above it starts on sagging lines. Model two steps in each: a {lh:g} mm layer bridging one way "
                        f"leaving a slot the width of the hole, then a {lh:g} mm layer bridging the other way leaving a square, "
                        f"and the round hole lands on solid layers. Zero support. (Or print it the other way up.)")))

        worst = worst_of(cats)
        summary = (f"{len(findings)} counterbore(s) open downwards: the shoulder sags into the hole. Model the two "
                   f"{profile.layer_height_mm:g} mm bridging steps."
                   if findings else f"{len(holes)} vertical hole(s), no downward-facing counterbore shoulders. Fine.")
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst)
