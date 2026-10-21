"""Rule 04: where fillets win, the 0.4 mm edge break (advisory).

Sharp convex edges print fine but feel unfinished and chip; a 0.4 mm chamfer or fillet prints
support-free, hides the layer stair-step on the top edge, and on the bottom edge hides elephant's
foot. This rule lists the sharp edges and their length. It never fails a part.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity
from layerwise.rules.geometry import PLATE_TOL, cylinders

SHARP_DEG = 60.0            # dihedral change that counts as a sharp edge
MIN_CHAIN_MM = 8.0          # ignore shorter edge chains
MAX_FINDINGS = 12


class EdgeBreakRule(Rule):
    id = "04"
    title = "Where fillets win - 0.4 mm edge break"
    short = "Advisory: sharp outer and top edges that a 0.4 mm chamfer or fillet would finish."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        mesh = model.mesh
        adj = mesh.face_adjacency
        ang = mesh.face_adjacency_angles
        convex = mesh.face_adjacency_convex
        sharp = (ang >= math.radians(SHARP_DEG)) & convex
        # edges inside detected cylinders are tessellation artefacts, never real sharp edges
        in_cyl = np.zeros(len(mesh.faces), dtype=bool)
        for c in cylinders(model):
            in_cyl[c.tris] = True
        sharp &= ~(in_cyl[adj[:, 0]] & in_cyl[adj[:, 1]])
        rows = np.flatnonzero(sharp)
        edges = mesh.face_adjacency_edges[rows]
        V = mesh.vertices
        seg = V[edges]                                   # (n, 2, 3)
        length = np.linalg.norm(seg[:, 0] - seg[:, 1], axis=1)
        total = float(length.sum())

        findings: list[Finding] = []
        if len(rows):
            # chain edges that share vertices
            from scipy.sparse import coo_matrix
            from scipy.sparse.csgraph import connected_components
            nv = len(V)
            g = coo_matrix((np.ones(len(edges)), (edges[:, 0], edges[:, 1])), shape=(nv, nv))
            _, labels = connected_components(g, directed=False)
            lab = labels[edges[:, 0]]
            for L in np.unique(lab):
                sel = lab == L
                chain_len = float(length[sel].sum())
                if chain_len < MIN_CHAIN_MM:
                    continue
                s = seg[sel]
                zmax = float(s[:, :, 2].max())
                on_plate = zmax <= PLATE_TOL
                faces = np.unique(adj[rows[sel]].ravel())
                centroid = s.reshape(-1, 3).mean(axis=0)
                if on_plate:
                    title = f"Bottom edge, {chain_len:.0f} mm"
                    detail = ("A 0.4 to 0.6 mm chamfer here prints support-free and hides elephant's foot, "
                              "so the part sits flat and the first layer stops bulging past the wall.")
                    kind, group = "bottom edge", "{n} bottom edges, {lo:.0f} to {hi:.0f} mm ({total:.0f} mm in all)"
                    advice = ("A 0.4 to 0.6 mm chamfer on them prints support-free and hides elephant's foot, "
                              "so the part sits flat and the first layer stops bulging past the wall.")
                else:
                    title = f"Sharp edge, {chain_len:.0f} mm"
                    detail = ("A 0.4 mm fillet or chamfer prints support-free, stops the edge chipping, and softens "
                              "the layer stair-step. Use it on outer and top edges; leave inner corners sharp or filleted "
                              "as you like, both print.")
                    kind, group = "sharp edge", "{n} sharp edges, {lo:.0f} to {hi:.0f} mm ({total:.0f} mm in all)"
                    advice = detail
                findings.append(Finding(Severity.OK, title, detail, centroid=centroid, triangles=faces, lines=s, area_mm2=chain_len,
                                        kind=kind, value=chain_len, group=group, advice=advice))
            findings.sort(key=lambda f: -f.area_mm2)
            findings = findings[:MAX_FINDINGS]

        # Existing small edge breaks: convex cylinders with a small radius
        breaks = [c for c in cylinders(model) if not c.concave and c.radius <= 1.5 and c.coverage_deg >= 60]
        if breaks:
            findings.insert(0, Finding(Severity.OK, f"{len(breaks)} edge break(s) already modelled",
                                       f"Radii {min(c.radius for c in breaks):.1f} to {max(c.radius for c in breaks):.1f} mm. Good.",
                                       centroid=None, triangles=np.concatenate([c.tris for c in breaks])))

        summary = (f"Advisory: {total:.0f} mm of sharp convex edges in {len(findings)} chain(s). A 0.4 mm edge break finishes them."
                   if total > 0 else "No sharp convex edges. Edges are already broken or the part is all curves.")
        return RuleResult(rule_id=self.id, summary=summary, categories=None, findings=findings, worst=Severity.OK,
                          extra={"sharp_length_mm": total})
