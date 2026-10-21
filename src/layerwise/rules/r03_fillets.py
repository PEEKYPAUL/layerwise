"""Rule 03: chamfers beat fillets underneath.

A concave fillet that sits under an overhang runs from vertical to horizontal, so its top band is
always past the overhang limit: it needs support and gets scarred when the support comes off. A
45 degree chamfer in the same place prints clean. Internal fillets where walls meet, and fillets
that face upwards, are fine and spread load, so they are reported as OK.
"""
from __future__ import annotations

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, region_centroid, worst_of
from layerwise.rules.geometry import cylinders, overhang_angle
from layerwise.rules.r01_overhang import thresholds


class ChamferVsFilletRule(Rule):
    id = "03"
    title = "Chamfers beat fillets underneath"
    short = "Concave curved faces facing down need support; a 45° chamfer in the same place does not."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        mesh = model.mesh
        cats = np.full(len(mesh.faces), int(Severity.NEUTRAL), dtype=np.int8)
        angle = overhang_angle(model)
        safe_deg, limit_deg = thresholds(profile)
        findings: list[Finding] = []
        n_bad = 0
        for c in cylinders(model):
            if not c.concave or c.is_hole or c.radius > 50:
                continue
            down = mesh.face_normals[c.tris][:, 2] < -1e-4
            if not down.any():
                sev = Severity.OK
                title = f"Internal R{c.radius:.1f} fillet, faces up or sideways"
                detail = f"{c.length:.0f} mm long. Fine: it spreads load where the walls meet and prints clean."
                kind, group = "internal fillet", "{n} internal fillets, R{lo:.1f} to R{hi:.1f}, facing up or sideways"
                advice = "{area:.0f} mm² in all. Fine: they spread load where the walls meet and print clean."
            else:
                worst_angle = float(angle[c.tris][down].max())
                kind, group = "fillet under an overhang", "{n} fillets under overhangs, R{lo:.1f} to R{hi:.1f}"
                if worst_angle > limit_deg:
                    sev = Severity.FAIL
                    n_bad += 1
                    title = f"R{c.radius:.1f} fillet under an overhang, runs to {worst_angle:.0f}°"
                    detail = (f"{c.length:.0f} mm long. Its top band is past the {limit_deg:.0f}° limit at "
                              f"{profile.layer_label} layers, so it needs support and gets scarred when the support comes off. "
                              f"Replace it with a 45° chamfer of the same size: that prints support-free.")
                    advice = (f"{{area:.0f}} mm² in all. Their top bands are past the {limit_deg:.0f}° limit at "
                              f"{profile.layer_label} layers, so they need support and get scarred when it comes off. "
                              f"Replace them with 45° chamfers of the same size: those print support-free.")
                elif worst_angle > safe_deg:
                    sev = Severity.WARN
                    title = f"R{c.radius:.1f} fillet under an overhang, reaches {worst_angle:.0f}°"
                    detail = (f"{c.length:.0f} mm long. Prints without support but the top of the curve "
                              f"({safe_deg:.0f}° to {limit_deg:.0f}°) will be rough. A chamfer is cleaner.")
                    advice = (f"{{area:.0f}} mm² in all. They print without support but the tops of the curves "
                              f"({safe_deg:.0f}° to {limit_deg:.0f}°) will be rough. Chamfers are cleaner.")
                else:
                    sev = Severity.OK
                    title = f"R{c.radius:.1f} partial fillet, stays under {worst_angle:.0f}°"
                    detail = f"{c.length:.0f} mm long. Shallow enough to print clean."
                    kind, group = "partial fillet", "{n} partial fillets, R{lo:.1f} to R{hi:.1f}"
                    advice = "{area:.0f} mm² in all. Shallow enough to print clean."
            cats[c.tris] = int(sev)
            findings.append(Finding(sev, title, detail, centroid=region_centroid(model, c.tris), triangles=c.tris, area_mm2=c.area,
                                    kind=kind, value=float(c.radius), group=group, advice=advice))

        if model.kind == "brep":
            # Torus faces are fillets around curved edges; flag the ones that face down and exceed the limit
            for fid, info in model.faces.items():
                if info.surface != "torus" or model.face_ids is None:
                    continue
                tris = np.flatnonzero(model.face_ids == fid)
                if len(tris) == 0:
                    continue
                down = mesh.face_normals[tris][:, 2] < -1e-4
                if not down.any():
                    continue
                worst_angle = float(angle[tris][down].max())
                sev = Severity.FAIL if worst_angle > limit_deg else Severity.WARN if worst_angle > safe_deg else Severity.OK
                if sev != Severity.OK:
                    n_bad += sev == Severity.FAIL
                    cats[tris] = int(sev)
                    r = info.radius or 0.0
                    findings.append(Finding(sev, f"R{r:.1f} curved fillet facing down, runs to {worst_angle:.0f}°",
                                            f"{info.area:.0f} mm². Same story as a straight fillet under an overhang: chamfer it.",
                                            centroid=region_centroid(model, tris), triangles=tris, area_mm2=float(info.area),
                                            kind="curved fillet", value=float(r),
                                            group="{n} curved fillets facing down, R{lo:.1f} to R{hi:.1f}",
                                            advice="{area:.0f} mm² in all. Same story as a straight fillet under an overhang: chamfer them."))

        findings.sort(key=lambda f: (-int(f.severity), -f.area_mm2))
        worst = worst_of(cats)
        if not findings:
            summary = "No fillets found. Nothing to check."
        elif n_bad == 0:
            summary = f"{len(findings)} fillet(s) found, none under an overhang. Fine."
        else:
            summary = f"{n_bad} fillet(s) under overhangs need support. Swap them for 45° chamfers."
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst)
