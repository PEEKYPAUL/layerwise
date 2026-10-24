"""Rule 01: the 45 degree rule, made layer-height aware.

A downward-facing surface is printable when each layer's outward step is small enough that it
still lands on the layer below. The step is `layer_height * tan(angle)` where angle is measured
from vertical, and it has to stay under about half an extrusion width. So:

    safe angle  = atan(0.50 * line_width / layer_height)   -> green
    limit angle = atan(0.80 * line_width / layer_height)   -> amber up to here, red beyond

At 0.2 mm layers with a 0.45 mm line that gives 48 and 61 degrees, the sheet's 45 / 60.
Thinner layers earn you steeper overhangs, thicker layers lose them, which is exactly the
effect the layer-height dropdown should show.

Faces sitting on the build plate are exempt, as are near-flat faces whose "overhang" is really
a bridge (rule 02 deals with those; here they are still flagged red if unsupported).

A round boss on its side (a convex cylinder with a horizontal axis, wrapping all the way round) is
listed as its own finding: its curved underside is the overhang, and the DfAM fix is a shape, not a
support (make it square with chamfered edges, or flatten its underside; Paul's own parts, 24/10/2026).
Scan and fix offers both on a STEP model.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, connected_regions
from layerwise.rules.geometry import ceilings, cylinders

PLATE_TOLERANCE_MM = 0.05     # a face this close to Z = 0 counts as on the plate
BOSS_MIN_COVER_DEG = 300.0    # a convex cylinder wrapping this far round is a boss, not a fillet
BOSS_MAX_R_MM = 30.0          # wider than this it is a round body, not a boss to square off
BOSS_MIN_LEN_MM = 2.0
ELEPHANT_FOOT_MM = 0.5        # a chamfer or fillet this low on the bottom edge is the elephant's-foot fix, not an overhang
MIN_REPORT_AREA_MM2 = 2.0     # ignore specks smaller than this in the findings list


def thresholds(profile: PrinterProfile) -> tuple[float, float]:
    """(safe_deg, limit_deg) measured from vertical."""
    ratio = profile.line_width_mm / profile.layer_height_mm
    safe = math.degrees(math.atan(0.50 * ratio))
    limit = math.degrees(math.atan(0.80 * ratio))
    return min(safe, 80.0), min(limit, 85.0)


class OverhangRule(Rule):
    id = "01"
    title = "The 45° rule"
    short = "Colours every downward-facing surface by how far it leans past vertical."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        mesh = model.mesh
        normals = mesh.face_normals
        nz = np.clip(normals[:, 2], -1.0, 1.0)

        # Overhang angle from vertical for downward faces: asin(-nz). Vertical wall = 0, flat ceiling = 90.
        angle = np.degrees(np.arcsin(np.clip(-nz, 0.0, 1.0)))
        # Everything that is not clearly facing up gets judged: vertical walls are the 0 degree case (green)
        downward = nz < 1e-4

        # Build-plate faces: downward and all three vertices near Z = 0
        vz = mesh.vertices[:, 2][mesh.faces]
        on_plate = downward & (vz.max(axis=1) <= PLATE_TOLERANCE_MM)
        # The bottom-edge chamfer (0.1 to 0.5 mm) sits inside the squashed first layers and prints as them
        foot = downward & (vz.max(axis=1) <= ELEPHANT_FOOT_MM)

        safe_deg, limit_deg = thresholds(profile)
        cats = np.full(len(mesh.faces), int(Severity.NEUTRAL), dtype=np.int8)
        cats[downward] = int(Severity.OK)
        cats[downward & (angle > safe_deg)] = int(Severity.WARN)
        cats[downward & (angle > limit_deg)] = int(Severity.FAIL)
        cats[foot] = int(Severity.OK)
        cats[on_plate] = int(Severity.NEUTRAL)
        # Flat undersides are bridges or cantilevers (rule 02) and round holes have their own rule (06):
        # leave both out here so each problem is reported once, with the right fix
        for c in ceilings(model):
            cats[c.tris] = int(Severity.NEUTRAL)
        for cyl in cylinders(model):
            if cyl.is_hole or (cyl.concave and (mesh.face_normals[cyl.tris][:, 2] < -1e-4).any()):
                cats[cyl.tris] = int(Severity.NEUTRAL)      # holes: rule 06; concave fillets facing down: rule 03

        areas = mesh.area_faces
        fail_area = float(areas[cats == Severity.FAIL].sum())
        warn_area = float(areas[cats == Severity.WARN].sum())

        findings: list[Finding] = []
        taken = np.zeros(len(mesh.faces), dtype=bool)
        for cyl in cylinders(model):
            if cyl.concave or cyl.is_hole or not cyl.horizontal or cyl.coverage_deg < BOSS_MIN_COVER_DEG \
                    or cyl.radius > BOSS_MAX_R_MM or cyl.length < BOSS_MIN_LEN_MM:
                continue
            bad = cyl.tris[cats[cyl.tris] == int(Severity.FAIL)]
            if len(bad) == 0:
                continue
            taken[cyl.tris] = True
            fail = float(areas[bad].sum())
            extra: dict = {}
            if model.kind == "brep" and model.face_ids is not None:
                extra["fix"] = {"axis": cyl.axis.copy(), "center": cyl.center.copy(), "radius": float(cyl.radius),
                                "length": float(cyl.length), "faces": [int(f) for f in np.unique(model.face_ids[cyl.tris])]}
            findings.append(Finding(
                Severity.FAIL, f"Ø{cyl.diameter:.1f} round boss on its side, {cyl.length:.0f} mm long",
                f"Its curved underside is {fail:.0f} mm² of overhang past {limit_deg:.0f}°, awkward to support (the support "
                f"follows the curve and scars it). Make it square with chamfered edges, or flatten its underside, so a "
                f"plain block of support sits under a flat face.",
                centroid=cyl.center.copy(), triangles=cyl.tris, area_mm2=cyl.area,
                kind="round boss on its side", value=float(cyl.diameter),
                group="{n} round bosses on their sides, Ø{lo:.1f} to Ø{hi:.1f}",
                advice="Their curved undersides are awkward to support. Make them square with chamfered edges, or "
                       "flatten their undersides, so a plain block of support sits under a flat face.",
                extra=extra))
        for sev in (Severity.FAIL, Severity.WARN):
            for region in connected_regions(model, (cats == sev) & ~taken):
                area = float(areas[region].sum())
                if area < MIN_REPORT_AREA_MM2:
                    continue
                centroid = (mesh.triangles_center[region] * areas[region, None]).sum(axis=0) / area
                worst = float(angle[region].max())
                mean = float(np.average(angle[region], weights=areas[region]))
                if sev == Severity.FAIL:
                    title = f"Overhang {mean:.0f}° (up to {worst:.0f}°)"
                    detail = (f"{area:.0f} mm² leans past {limit_deg:.0f}°. It will droop without support. "
                              f"Chamfer it to {safe_deg:.0f}° or less, re-orient, or add a support.")
                    kind, group = "overhang", "{n} overhangs, {lo:.0f}° to {hi:.0f}°"
                    advice = (f"{{area:.0f}} mm² in {{n}} places leans past {limit_deg:.0f}°. They will droop without support. "
                              f"Chamfer them to {safe_deg:.0f}° or less, re-orient, or add supports.")
                else:
                    title = f"Steep overhang {mean:.0f}°"
                    detail = f"{area:.0f} mm² between {safe_deg:.0f}° and {limit_deg:.0f}°. Prints, but the underside will be rough."
                    kind, group = "steep overhang", "{n} steep overhangs, {lo:.0f}° to {hi:.0f}°"
                    advice = (f"{{area:.0f}} mm² in {{n}} places between {safe_deg:.0f}° and {limit_deg:.0f}°. "
                              f"They print, but the undersides will be rough.")
                findings.append(Finding(sev, title, detail, centroid=centroid, triangles=region, area_mm2=area,
                                        kind=kind, value=mean, group=group, advice=advice))

        worst = Severity.FAIL if fail_area > 0 else Severity.WARN if warn_area > 0 else Severity.OK
        if worst == Severity.OK:
            summary = f"No overhangs past {safe_deg:.0f}° at {profile.layer_label} layers."
        else:
            summary = (f"{fail_area:.0f} mm² past {limit_deg:.0f}° will fail, {warn_area:.0f} mm² past {safe_deg:.0f}° "
                       f"will be rough, at {profile.layer_label} layers.")
        return RuleResult(
            rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst,
            extra={"safe_deg": safe_deg, "limit_deg": limit_deg, "fail_area": fail_area, "warn_area": warn_area,
                   "angle": angle},
        )
