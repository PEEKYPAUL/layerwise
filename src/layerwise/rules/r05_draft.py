"""Rule 05: draft angles, leave them out.

Injection moulding needs 1 to 3 degrees of draft so the part releases from the tool. On an FDM
printer that same draft gives tapered fits, banded walls (the stair-step shows on a slight slope)
and dimensions that are only right at one height. Walls modelled at 90 degrees print crisp.

A drafted wall is a planar region tilted 0.5 to 6 degrees from vertical, with some height to it.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, connected_regions, region_centroid, worst_of
from layerwise.rules.geometry import cylinders

MIN_DRAFT_DEG = 0.5
MAX_DRAFT_DEG = 6.0
MIN_AREA_MM2 = 20.0
MIN_HEIGHT_MM = 4.0


class DraftAngleRule(Rule):
    id = "05"
    title = "Draft angles"
    short = "Faces tilted 1° to 5° off vertical, usually carried over from a moulding design."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        mesh = model.mesh
        nz = mesh.face_normals[:, 2]
        tilt = np.degrees(np.arcsin(np.clip(np.abs(nz), 0.0, 1.0)))
        mask = (tilt >= MIN_DRAFT_DEG) & (tilt <= MAX_DRAFT_DEG)
        for c in cylinders(model):
            mask[c.tris] = False
        # planar regions only: join neighbours across (nearly) flat edges
        flat = mesh.face_adjacency_angles <= math.radians(0.5)
        cats = np.full(len(mesh.faces), int(Severity.NEUTRAL), dtype=np.int8)
        findings: list[Finding] = []
        for tris in connected_regions(model, mask, edge_ok=flat):
            area = float(mesh.area_faces[tris].sum())
            if area < MIN_AREA_MM2:
                continue
            vz = mesh.vertices[np.unique(mesh.faces[tris])][:, 2]
            height = float(vz.max() - vz.min())
            if height < MIN_HEIGHT_MM:
                continue
            deg = float(np.average(tilt[tris], weights=mesh.area_faces[tris]))
            leans_in = float(np.average(nz[tris], weights=mesh.area_faces[tris])) > 0
            offset = height * math.tan(math.radians(deg))
            cats[tris] = int(Severity.WARN)
            direction = "leans in" if leans_in else "leans out"
            centroid = region_centroid(model, tris)
            extra: dict = {"draft_deg": deg}
            if model.kind == "brep" and model.face_ids is not None:
                # What Scan and fix needs to straighten this wall: its B-rep faces and its height range
                normal = np.average(mesh.face_normals[tris], axis=0, weights=mesh.area_faces[tris])
                extra["fix"] = {"faces": [int(f) for f in np.unique(model.face_ids[tris])],
                                "center": np.asarray(centroid, dtype=float), "normal": normal / max(np.linalg.norm(normal), 1e-12),
                                "z_lo": float(vz.min()), "z_hi": float(vz.max()), "deg": deg, "leans_in": bool(leans_in),
                                "axis": None}
            findings.append(Finding(
                Severity.WARN, f"Drafted wall, {deg:.1f}° off vertical",
                f"{area:.0f} mm² over {height:.0f} mm, {direction}; top and bottom differ by {offset:.2f} mm. Model it at 90°.",
                centroid=centroid, triangles=tris, area_mm2=area, extra=extra,
                kind="drafted wall", value=deg, group="{n} drafted walls, {lo:.1f}° to {hi:.1f}° off vertical",
                advice="{area:.0f} mm² of wall in {n} places leans off vertical. Model them at 90°."))

        worst = worst_of(cats)
        summary = (f"{len(findings)} drafted wall(s). Model them at 90°."
                   if findings else "No drafted walls.")
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst)
