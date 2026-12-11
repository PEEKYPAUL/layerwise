"""Rule 03: chamfers beat fillets underneath.

A concave fillet that sits under an overhang runs from vertical to horizontal, so its top band is
always past the overhang limit: it needs support and gets scarred when the support comes off. A
45 degree chamfer in the same place prints clean. Internal fillets where walls meet, and fillets
that face upwards, are fine and spread load, so they are reported as OK.

A fillet smaller than the printer can draw is reported as OK too (the first training part, 11/12/2026: a moulded trim
with an R0.2 edge break on every corner, six of them listed as failing and offered a chamfer the kernel could not
build). The part of a fillet that runs past the overhang limit steps out r x cos(limit) sideways: 0.1 mm for R0.2
at 0.2 mm layers, where a printed line is 0.45 mm wide. Under one line width nothing hangs; the slicer prints the
corner square whatever the model says, and a chamfer in its place would print the same.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, region_centroid, worst_of
from layerwise.rules.geometry import boundary_dihedral, cylinders, overhang_angle
from layerwise.rules.r01_overhang import thresholds

FILLET_MAX_EDGE_DEG = 30.0   # a blend meets its neighbours tangent; past this it is the wall of a hole, slot or pocket


def fillet_reach(radius: float, limit_deg: float) -> float:
    """How far sideways the part of a quarter-round fillet past the overhang limit steps out, in mm."""
    return float(radius) * math.cos(math.radians(limit_deg))


def small_fillet(radius: float, limit_deg: float, profile: PrinterProfile) -> bool:
    """A fillet whose failing band is narrower than one printed line: nothing hangs, nothing to fix."""
    return fillet_reach(radius, limit_deg) < profile.line_width_mm


class ChamferVsFilletRule(Rule):
    id = "03"
    title = "Chamfers"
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
            if boundary_dihedral(mesh, c.tris) > FILLET_MAX_EDGE_DEG:
                continue    # meets its neighbours square: the rounded end of a slot, say, which check 06 owns
            down = mesh.face_normals[c.tris][:, 2] < -1e-4
            if not down.any():
                sev = Severity.OK
                title = f"Internal R{c.radius:.1f} fillet, faces up or sideways"
                detail = f"{c.length:.0f} mm long. Fine, prints clean."
                kind, group = "internal fillet", "{n} internal fillets, R{lo:.1f} to R{hi:.1f}, facing up or sideways"
                advice = "{area:.0f} mm² in all. Fine, they print clean."
            else:
                worst_angle = float(angle[c.tris][down].max())
                kind, group = "fillet under an overhang", "{n} fillets under overhangs, R{lo:.1f} to R{hi:.1f}"
                if worst_angle > safe_deg and small_fillet(c.radius, limit_deg, profile):
                    sev = Severity.OK
                    title = f"R{c.radius:.1f} fillet under an overhang, too small to matter"
                    detail = (f"{c.length:.0f} mm long. It steps out {fillet_reach(c.radius, limit_deg):.2f} mm past the "
                              f"limit, less than one {profile.line_width_mm:g} mm printed line: it prints as a square "
                              "corner either way. Nothing to change.")
                    kind, group = "small fillet", "{n} small fillets under overhangs, R{lo:.1f} to R{hi:.1f}"
                    advice = ("{area:.0f} mm² in all, each smaller than one printed line. They print as square corners "
                              "either way. Nothing to change.")
                elif worst_angle > limit_deg:
                    sev = Severity.FAIL
                    n_bad += 1
                    title = f"R{c.radius:.1f} fillet under an overhang, runs to {worst_angle:.0f}°"
                    detail = (f"{c.length:.0f} mm long, past the {limit_deg:.0f}° limit. Needs support and scars when it comes off. "
                              f"Use a 45° chamfer of the same size instead.")
                    advice = (f"{{area:.0f}} mm² in all, past the {limit_deg:.0f}° limit. They need support and scar when it comes "
                              f"off. Use 45° chamfers of the same size instead.")
                elif worst_angle > safe_deg:
                    sev = Severity.WARN
                    title = f"R{c.radius:.1f} fillet under an overhang, reaches {worst_angle:.0f}°"
                    detail = f"{c.length:.0f} mm long. Prints, but the top of the curve will be rough. A chamfer is cleaner."
                    advice = "{area:.0f} mm² in all. They print, but the tops of the curves will be rough. Chamfers are cleaner."
                else:
                    sev = Severity.OK
                    title = f"R{c.radius:.1f} partial fillet, stays under {worst_angle:.0f}°"
                    detail = f"{c.length:.0f} mm long. Shallow enough to print clean."
                    kind, group = "partial fillet", "{n} partial fillets, R{lo:.1f} to R{hi:.1f}"
                    advice = "{area:.0f} mm² in all. Shallow enough to print clean."
            cats[c.tris] = int(sev)
            centroid = region_centroid(model, c.tris)
            extra: dict = {}
            if sev != Severity.OK and model.kind == "brep" and model.face_ids is not None:
                # What Scan and fix needs to remove or replace this fillet: its B-rep faces (see layerwise/fix/fillets.py)
                extra["fix"] = {"faces": [int(f) for f in np.unique(model.face_ids[c.tris])], "radius": float(c.radius),
                                "center": np.asarray(centroid, dtype=float), "axis": c.axis.copy()}
            findings.append(Finding(sev, title, detail, centroid=centroid, triangles=c.tris, area_mm2=c.area,
                                    kind=kind, value=float(c.radius), group=group, advice=advice, extra=extra))

        if model.kind == "brep" and model.face_ids is not None:
            # Torus faces are fillets around curved edges, or round-overs on them. The pieces of one ring (CAD
            # splits a ring in halves) make one finding; only a CONCAVE ring is a fillet under an overhang, a convex
            # round-over facing down is a plain overhang and check 01's business (Paul's cowl, 29/10/2026)
            rings: dict[tuple, list[int]] = {}
            for fid, info in model.faces.items():
                if info.surface != "torus" or info.axis is None or info.location is None:
                    continue
                ax = info.axis / max(float(np.linalg.norm(info.axis)), 1e-12)
                if ax[np.argmax(np.abs(ax))] < 0:
                    ax = -ax
                key = (*np.round(ax, 3), *np.round(info.location, 2), round(info.radius or 0.0, 3), round(info.major or 0.0, 3))
                rings.setdefault(key, []).append(fid)
            for key, fids in rings.items():
                tris = np.flatnonzero(np.isin(model.face_ids, fids))
                if len(tris) == 0:
                    continue
                down = mesh.face_normals[tris][:, 2] < -1e-4
                if not down.any():
                    continue
                info = model.faces[fids[0]]
                ax = np.array(key[:3], dtype=float)
                centre = np.array(key[3:6], dtype=float)
                major = info.major or 0.0
                p = mesh.triangles_center[tris]
                q = p - centre
                radial = q - np.outer(q @ ax, ax)
                rn = np.maximum(np.linalg.norm(radial, axis=1), 1e-9)
                outward = p - (centre + major * radial / rn[:, None])          # from the tube's centre circle
                w = mesh.area_faces[tris]
                if float(np.average(np.einsum("ij,ij->i", outward, mesh.face_normals[tris]), weights=w)) > 0:
                    continue                                                    # convex: a round-over
                worst_angle = float(angle[tris][down].max())
                sev = Severity.FAIL if worst_angle > limit_deg else Severity.WARN if worst_angle > safe_deg else Severity.OK
                if sev != Severity.OK and small_fillet(info.radius or 0.0, limit_deg, profile):
                    sev = Severity.OK                                           # under a line width: nothing hangs
                if sev != Severity.OK:
                    n_bad += sev == Severity.FAIL
                    cats[tris] = int(sev)
                    r = info.radius or 0.0
                    area = float(w.sum())
                    centroid = region_centroid(model, tris)
                    # A ring round a hole on the same axis: how far the flat face runs from the ring to the bore,
                    # so the chamfer can be offered at that full width
                    cap = None
                    for c in cylinders(model):
                        if c.is_hole and abs(float(c.axis @ ax)) > 0.99 and c.radius < major:
                            off = c.center - centre
                            if float(np.linalg.norm(off - float(off @ ax) * ax)) <= 1.0:
                                cap = float(major + r - c.radius)
                    findings.append(Finding(sev, f"R{r:.1f} curved fillet facing down, runs to {worst_angle:.0f}°",
                                            f"{area:.0f} mm² facing down past the limit. Use a chamfer instead.",
                                            centroid=centroid, triangles=tris, area_mm2=area,
                                            kind="curved fillet", value=float(r),
                                            group="{n} curved fillets facing down, R{lo:.1f} to R{hi:.1f}",
                                            advice="{area:.0f} mm² in all, facing down past the limit. Use chamfers instead.",
                                            extra={"fix": {"faces": [int(f) for f in fids], "radius": float(r),
                                                           "center": np.asarray(centroid, dtype=float), "axis": None,
                                                           "cap": cap}}))

        findings.sort(key=lambda f: (-int(f.severity), -f.area_mm2))
        worst = worst_of(cats)
        if not findings:
            summary = "No fillets found. Nothing to check."
        elif n_bad == 0:
            summary = f"{len(findings)} fillet(s) found, none under an overhang. Fine."
        else:
            summary = f"{n_bad} fillet(s) under overhangs need support. Use 45° chamfers instead."
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst)
