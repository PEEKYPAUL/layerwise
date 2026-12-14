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

A flared lip is the other shape finding (29/10/2026, Paul's cowl inlet): a surface of revolution or a torus on
a vertical axis whose outer skin leaves the flat lip it starts from almost horizontal and only reaches the safe
angle some millimetres up. The band at the bottom is one finding with the skin's exact profile attached, and
Scan and fix fills under it with a cone, extends the lip, or trims it flat (fix/flares.py).
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, connected_regions
from layerwise.rules.geometry import ceilings, cylinders, held_undersides

PLATE_TOLERANCE_MM = 0.05     # a face this close to Z = 0 counts as on the plate
BOSS_MIN_COVER_DEG = 300.0    # a convex cylinder wrapping this far round is a boss, not a fillet
BOSS_MAX_R_MM = 30.0          # wider than this it is a round body, not a boss to square off
BOSS_MIN_LEN_MM = 2.0
ELEPHANT_FOOT_MM = 0.5        # a chamfer or fillet this low on the bottom edge is the elephant's-foot fix, not an overhang
MIN_REPORT_AREA_MM2 = 2.0     # ignore specks smaller than this in the findings list
LIP_PROFILE_SAMPLES = 160     # points along a revolved skin's profile, read off the B-rep
LIP_BAND_SLACK_MM = 0.3       # flagged triangles this far above the station still belong to the lip band


def thresholds(profile: PrinterProfile) -> tuple[float, float]:
    """(safe_deg, limit_deg) measured from vertical."""
    ratio = profile.line_width_mm / profile.layer_height_mm
    safe = math.degrees(math.atan(0.50 * ratio))
    limit = math.degrees(math.atan(0.80 * ratio))
    return min(safe, 80.0), min(limit, 85.0)


def _face_profile(model: LoadedModel, fid: int, axis: np.ndarray, foot: np.ndarray) -> np.ndarray | None:
    """One face's (r, z) samples along its profile direction (v), read off the B-rep surface."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    face = model.brep_face(fid)
    if face is None:
        return None
    ad = BRepAdaptor_Surface(face)
    u = 0.5 * (ad.FirstUParameter() + ad.LastUParameter())
    v0, v1 = ad.FirstVParameter(), ad.LastVParameter()
    pts = []
    for k in range(LIP_PROFILE_SAMPLES + 1):
        p = ad.Value(u, v0 + (v1 - v0) * k / LIP_PROFILE_SAMPLES)
        q = np.array([p.X(), p.Y(), p.Z()]) - foot
        along = float(q @ axis)
        pts.append((float(np.linalg.norm(q - along * axis)), float(p.Z())))
    return np.array(pts)


def _revolved_groups(model: LoadedModel) -> list[tuple[np.ndarray, np.ndarray, list[int], np.ndarray]]:
    """Revolved B-rep faces (surfaces of revolution and tori) on a vertical axis, the pieces of one skin grouped
    (same axis, same profile ends: the inner and outer skins of a shell share the axis but not the profile):
    (axis pointing up, a point on the axis, face indices, the skin's (r, z) profile sorted by z)."""
    if model.kind != "brep" or model.face_ids is None:
        return []
    groups: dict[tuple, tuple[np.ndarray, np.ndarray, list[int], list[np.ndarray]]] = {}
    for fid, info in model.faces.items():
        if info.surface not in ("revolution", "torus") or info.axis is None or info.location is None:
            continue
        ax = info.axis / max(float(np.linalg.norm(info.axis)), 1e-12)
        if abs(float(ax[2])) < math.cos(math.radians(5)):
            continue
        if ax[2] < 0:
            ax = -ax
        foot = info.location - ax * float(info.location @ ax)
        prof = _face_profile(model, fid, ax, foot)
        if prof is None or len(prof) < 4:
            continue
        ends = sorted((tuple(np.round(prof[0], 1)), tuple(np.round(prof[-1], 1))))
        key = (info.surface, *np.round(foot, 2), *ends[0], *ends[1])
        if key not in groups:
            groups[key] = (ax, foot, [], [])
        groups[key][2].append(fid)
        groups[key][3].append(prof)
    out = []
    for ax, foot, fids, profs in groups.values():
        prof = np.vstack(profs)
        prof = prof[np.argsort(prof[:, 1], kind="stable")]
        keep = np.concatenate([[True], np.diff(prof[:, 1]) > 1e-4])
        out.append((ax, foot, fids, prof[keep]))
    return out


def _station(prof: np.ndarray, angle_deg: float) -> int | None:
    """Index of the lowest profile sample above which the skin never leans past angle_deg (None if never)."""
    dr, dz = np.diff(prof[:, 0]), np.diff(prof[:, 1])
    slope = np.degrees(np.arctan2(np.abs(dr), np.maximum(dz, 1e-9)))
    bad = np.flatnonzero(slope > angle_deg)
    i = int(bad[-1]) + 1 if len(bad) else 0
    return i if i < len(prof) else None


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
        for h in held_undersides(model):
            cats[h.tris] = int(Severity.NEUTRAL)             # resting on a support body a layer under it: rule 02 says so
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
        for axis, foot, fids, prof in _revolved_groups(model):
            tris = np.flatnonzero(np.isin(model.face_ids, fids))
            flagged = tris[(cats[tris] >= int(Severity.WARN)) & ~taken[tris]]
            if len(flagged) == 0 or len(prof) < 4:
                continue
            z_lip = float(prof[0, 1])
            zc = mesh.triangles_center[flagged][:, 2]
            if float(zc.min()) > z_lip + 1.0:
                continue                                           # the band does not start at the skin's bottom edge
            rel = mesh.triangles_center[flagged] - foot
            radial = rel - np.outer(rel @ axis, axis)
            if float(np.average(np.einsum("ij,ij->i", radial, normals[flagged]), weights=areas[flagged])) <= 0:
                continue                                           # an inside skin leaning in: not this fix
            i_safe = _station(prof, safe_deg - 0.5)
            if not i_safe:
                continue
            z_safe, r_safe = float(prof[i_safe, 1]), float(prof[i_safe, 0])
            band = flagged[zc <= z_safe + LIP_BAND_SLACK_MM]
            area = float(areas[band].sum())
            if len(band) == 0 or area < MIN_REPORT_AREA_MM2:
                continue
            taken[band] = True
            sev = Severity.FAIL if (cats[band] == int(Severity.FAIL)).any() else Severity.WARN
            worst = float(angle[band].max())
            centroid = (mesh.triangles_center[band] * areas[band, None]).sum(axis=0) / area
            r_lip = float(prof[0, 0])
            vz = mesh.vertices[:, 2]
            at_lip = np.flatnonzero(np.abs(vz - z_lip) <= 0.1)
            rv = np.linalg.norm((mesh.vertices[at_lip] - foot) - np.outer((mesh.vertices[at_lip] - foot) @ axis, axis), axis=1)
            inside = rv[rv <= r_lip + 0.05]
            r_bore = float(inside.min()) if len(inside) else r_lip
            h = z_safe - z_lip
            findings.append(Finding(
                sev, f"Flared lip Ø{2 * r_lip:.0f}, {worst:.0f}° at the lip, {safe_deg:.0f}° only {h:.1f} mm up",
                f"This revolved skin leaves its flat lip almost horizontal and only reaches {safe_deg:.0f}° {h:.1f} mm "
                f"up: {area:.0f} mm² of overhang in a ring right at the bottom, where support scars the surface. Fill "
                f"under the flare with a cone (the opening and the inside stay as they are), extend the lip at the same "
                f"angle, or trim the lip flat at that height.",
                centroid=centroid, triangles=band, area_mm2=area, kind="flared lip", value=worst,
                group="{n} flared lips, {lo:.0f}° to {hi:.0f}° at the lip",
                advice=f"Their revolved skins leave the flat lip almost horizontal. Fill under each flare with a cone, "
                       f"extend the lip, or trim it flat where the skin reaches {safe_deg:.0f}°.",
                extra={"fix": {"axis": axis.copy(), "center": np.array([foot[0], foot[1], z_lip]), "z_lip": z_lip,
                               "r_lip": r_lip, "r_bore": r_bore, "z_safe": z_safe, "r_safe": r_safe,
                               "profile": prof.tolist(), "faces": [int(f) for f in fids]}}))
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
