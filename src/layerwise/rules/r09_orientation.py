"""Rule 09: orientation decides strength (and support).

Tries laying each large convex-hull face on the plate, plus the six axis directions, and scores
every candidate by the area that would need support (sloped past the limit, or a flat ceiling),
then by height. The best few are listed with an Apply button; the current orientation is marked
amber when a candidate cuts the support area by a quarter or more.

Strength: layers are weakest in tension across the layer weld, so the detail text says which
way the layers run in each candidate so you can match it to the load.
"""
from __future__ import annotations

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity
from layerwise.rules.geometry import CEILING_MIN_DEG, PLATE_TOL, candidate_orientations, ceilings, held_undersides
from layerwise.rules.r01_overhang import thresholds

MAX_SUGGESTIONS = 5


def bridged_faces(model: LoadedModel, profile: PrinterProfile) -> np.ndarray:
    """Faces of the flat undersides that rule 02 passes as clean bridges (anchored both ends, span within the
    profile's clean limit) in the orientation as loaded. They print without support, so the as-loaded score
    must not count them (Paul's sample part, 22/10/2026: two modelled bridging steps read as 942 mm² of
    support and the rule asked for a flip). Candidates are rotated, so their ceilings are not classified and
    get no such credit: a candidate can look worse than it is, never better."""
    mask = np.zeros(len(model.mesh.faces), dtype=bool)
    for c in ceilings(model):
        if c.kind == "bridge" and c.span is not None and c.span <= profile.bridge_ok_mm:
            mask[c.tris] = True
    for h in held_undersides(model):
        mask[h.tris] = True                              # resting on a support body: no more support to count
    return mask


def score_orientation(model: LoadedModel, R: np.ndarray, limit_deg: float,
                      exempt: np.ndarray | None = None) -> dict:
    """Support area and height for the part rotated by R. `exempt` (a face mask, see bridged_faces) is only
    meaningful for the identity rotation and is ignored for any other."""
    mesh = model.mesh
    Rm = R[:3, :3]
    N = mesh.face_normals @ Rm.T
    V = mesh.vertices @ Rm.T
    nz = N[:, 2]
    angle = np.degrees(np.arcsin(np.clip(-nz, 0.0, 1.0)))
    vz = V[:, 2][mesh.faces]
    zmin = float(V[:, 2].min())
    on_plate = (nz < 0) & (vz.max(axis=1) <= zmin + PLATE_TOL)
    areas = mesh.area_faces
    sloped = (nz < 0) & ~on_plate & (angle > limit_deg) & (angle < CEILING_MIN_DEG)
    ceiling = (nz < 0) & ~on_plate & (angle >= CEILING_MIN_DEG)
    if exempt is not None and np.allclose(R, np.eye(4)):
        sloped &= ~exempt
        ceiling &= ~exempt
    ext = V.max(axis=0) - V.min(axis=0)
    return {
        "support_area": float(areas[sloped | ceiling].sum()),
        "sloped_area": float(areas[sloped].sum()),
        "ceiling_area": float(areas[ceiling].sum()),
        "contact_area": float(areas[on_plate].sum()),
        "height": float(ext[2]),
        "extents": ext,
    }


def best_orientation(model: LoadedModel, profile: PrinterProfile) -> tuple[str, np.ndarray, dict]:
    """The candidate with the least support area (ties: the shortest), as (label, 4x4 rotation, score).
    Returns the identity when the part is already in its best orientation."""
    _, limit_deg = thresholds(profile)
    exempt = bridged_faces(model, profile)
    scored = [(label, R, score_orientation(model, R, limit_deg, exempt)) for label, R in candidate_orientations(model)]
    scored.append(("As loaded", np.eye(4), score_orientation(model, np.eye(4), limit_deg, exempt)))
    scored.sort(key=lambda t: (round(t[2]["support_area"]), t[2]["height"]))
    return scored[0]


class OrientationRule(Rule):
    id = "09"
    title = "Orientation of part"
    short = "Scores candidate orientations for support area and height; apply one with a click."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        _, limit_deg = thresholds(profile)
        exempt = bridged_faces(model, profile)
        current = score_orientation(model, np.eye(4), limit_deg, exempt)
        scored = []
        for label, R in candidate_orientations(model):
            s = score_orientation(model, R, limit_deg, exempt)
            scored.append((label, R, s))
        scored.sort(key=lambda t: (round(t[2]["support_area"]), t[2]["height"]))
        best = scored[0][2]
        improvement = (current["support_area"] - best["support_area"]) / max(current["support_area"], 1e-9)
        cur_sev = Severity.WARN if (current["support_area"] > 1.0 and improvement >= 0.25) else Severity.OK

        findings = [Finding(
            cur_sev, f"As loaded: {current['support_area']:.0f} mm² needs support, {current['height']:.0f} mm tall",
            (f"Overhangs {current['sloped_area']:.0f} mm², ceilings {current['ceiling_area']:.0f} mm², "
             f"{current['contact_area']:.0f} mm² on the plate."
             + (f" {model.mesh.area_faces[exempt].sum():.0f} mm² of clean bridges not counted." if exempt.any() else "")
             + " Layers are weakest pulled apart, so keep the main load in the plane of the plate."
             + (f" A candidate below cuts the support by {improvement * 100:.0f}%." if cur_sev == Severity.WARN else "")),
            centroid=None, extra={"current": True})]

        # A part standing on a point or an edge of a curved skin: nothing to stick to the plate, and no first
        # layer for a slicer to print (Paul's second trim, 14/12/2026: 0.3 mm², and the slicer said only "Errors")
        from layerwise.slicer.engine import NO_FIRST_LAYER_MM2, first_layer_area
        contact = first_layer_area(model.mesh, profile.layer_height_mm)
        standing = contact is not None and contact < NO_FIRST_LAYER_MM2
        if standing:
            findings.insert(0, Finding(
                Severity.FAIL, f"Almost nothing on the plate: {contact:.1f} mm² in the first layer",
                f"As it stands the part touches the build plate on {contact:.1f} mm²: a point or an edge of a curved "
                "face. There is no first layer to print and nothing to hold it down, and a slicer will refuse it "
                "without supports. Lay a flat face down (Lay on face, or a candidate below), or give it a flat bottom.",
                centroid=None, extra={"contact_mm2": contact}))

        shown = 0
        listed: set[tuple] = set()
        for label, R, s in scored:
            if np.allclose(R, np.eye(4)):
                continue
            if shown >= MAX_SUGGESTIONS:
                break
            # two hull faces can lean the same way by a few degrees and score alike: one line is enough
            key = (label.split(" (")[0], round(s["support_area"]), round(s["height"]), round(s["contact_area"]))
            if key in listed:
                continue
            listed.add(key)
            shown += 1
            delta = s["support_area"] - current["support_area"]
            verdict = ("less" if delta < 0 else "more") + " support than now" if abs(delta) > 1 else "the same support as now"
            findings.append(Finding(
                Severity.OK, f"{label}: {s['support_area']:.0f} mm² support, {s['height']:.0f} mm tall",
                f"{abs(delta):.0f} mm² {verdict}; {s['contact_area']:.0f} mm² on the plate. "
                "Click Apply orientation to rotate the model and re-run every check.",
                centroid=None, extra={"rotation": R, "label": label}))

        summary = (f"As loaded needs {current['support_area']:.0f} mm² of support; best candidate {best['support_area']:.0f} mm². "
                   + ("Worth re-orienting." if cur_sev == Severity.WARN else "Already close to the best."))
        if standing:
            cur_sev = Severity.FAIL
            summary = f"The part touches the plate on only {contact:.1f} mm²: no first layer to print. " + summary
        return RuleResult(rule_id=self.id, summary=summary, categories=None, findings=findings, worst=cur_sev,
                          extra={"current": current, "best": best})
