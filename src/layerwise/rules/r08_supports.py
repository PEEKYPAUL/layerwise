"""Rule 08: custom supports, placed by hand with a 0.2 mm breakaway gap.

Everything rule 01 fails (sloped past the limit), rule 02 fails (cantilevers, islands, bridges
beyond the limit) and rule 03 fails (fillets under overhangs) needs support. This rule groups those faces into support regions, drops a ray
from each to see what the support would stand on, and estimates the support volume. Standing on
the plate is clean; standing on the part scars it and may be trapped. Either way: place it
yourself in CAD as a solid body with a 0.2 mm gap, rather than letting the slicer fill every recess.
"""
from __future__ import annotations

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, connected_regions, region_centroid, worst_of
from layerwise.rules.geometry import support_landing
from layerwise.rules.r01_overhang import OverhangRule
from layerwise.rules.r02_bridging import BridgingRule
from layerwise.rules.r03_fillets import ChamferVsFilletRule

MIN_REGION_MM2 = 4.0
MAX_PILLARS = 14


class SupportsRule(Rule):
    id = "08"
    title = "Custom supports - 0.2 mm breakaway gap"
    short = "Shows where support is unavoidable, estimates its volume, and flags where it lands on the part."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        mesh = model.mesh
        r01 = OverhangRule().run(model, profile)
        r02 = BridgingRule().run(model, profile)
        r03 = ChamferVsFilletRule().run(model, profile)
        need = np.zeros(len(mesh.faces), dtype=bool)
        for r in (r01, r02, r03):
            if r.categories is not None:
                need |= r.categories == int(Severity.FAIL)
        cats = np.full(len(mesh.faces), int(Severity.NEUTRAL), dtype=np.int8)
        findings: list[Finding] = []
        total_volume = 0.0
        n_on_part = 0
        gap = profile.layer_height_mm
        for tris in connected_regions(model, need):
            area = float(mesh.area_faces[tris].sum())
            if area < MIN_REGION_MM2:
                continue
            drop, on_model = support_landing(model, tris)
            footprint = mesh.area_faces[tris] * np.abs(mesh.face_normals[tris][:, 2])
            volume = float((footprint * drop).sum())          # mm3
            total_volume += volume
            frac_on_part = float(footprint[on_model].sum() / max(footprint.sum(), 1e-9))
            height = float(np.average(drop, weights=np.maximum(footprint, 1e-9)))
            # pillars: a handful of sample columns from the face down to the landing point
            order = np.argsort(-mesh.area_faces[tris])[:MAX_PILLARS]
            tops = mesh.triangles_center[tris][order]
            bottoms = tops.copy()
            bottoms[:, 2] -= drop[order]
            lines = np.stack([tops, bottoms], axis=1)
            if frac_on_part > 0.3:
                sev = Severity.FAIL
                n_on_part += 1
                where = (f"{frac_on_part * 100:.0f}% of it stands on the part itself: it will scar the surface underneath and, "
                         f"if it sits inside a pocket, it may be trapped. Add a support blocker there, or model a breakaway "
                         f"body with a {gap:g} mm gap you can snap off, or re-orient (rule 09).")
                advice = (f"{{area:.0f}} mm² of overhang in {{n}} places, {{total:.1f}} cm³ of support in all, standing mostly on the "
                          f"part itself: it will scar the surfaces underneath and, inside a pocket, may be trapped. Add support "
                          f"blockers there, or model breakaway bodies with a {gap:g} mm gap you can snap off, or re-orient (rule 09).")
            else:
                sev = Severity.WARN
                where = (f"Stands on the build plate, so it comes away clean. Model it yourself as a solid body with a "
                         f"{gap:g} mm gap to the part rather than letting the slicer fill every recess.")
                advice = (f"{{area:.0f}} mm² of overhang in {{n}} places, {{total:.1f}} cm³ of support in all, standing on the build "
                          f"plate, so it comes away clean. Model it yourself as solid bodies with a {gap:g} mm gap to the part "
                          f"rather than letting the slicer fill every recess.")
            cats[tris] = int(sev)
            findings.append(Finding(
                sev, f"Support {area:.0f} mm², {height:.0f} mm tall, about {volume / 1000:.1f} cm³",
                where, centroid=region_centroid(model, tris), triangles=tris, lines=lines, area_mm2=area,
                extra={"volume_mm3": volume, "on_part": frac_on_part},
                kind="support region", value=volume / 1000,
                group="{n} support regions, {lo:.1f} to {hi:.1f} cm³ ({total:.1f} cm³ in all)", advice=advice))

        findings.sort(key=lambda f: (-int(f.severity), -f.extra.get("volume_mm3", 0)))
        worst = worst_of(cats)
        if not findings:
            summary = "No support needed at these settings."
        else:
            summary = (f"{len(findings)} support region(s), about {total_volume / 1000:.1f} cm³ in total; {n_on_part} stand on the part. "
                       f"Place them by hand with a {gap:g} mm gap.")
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst,
                          extra={"volume_mm3": total_volume})
