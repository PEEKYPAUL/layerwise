"""Rule 10: the 4-5-5 rule, settings finish the job.

Walls carry the strength in an FDM part, so the model has to leave room for them: a wall thinner
than two extrusion lines prints as one perimeter with gaps, and thinner than three has no room
for infill between its perimeters. Floors and roofs are measured in layers instead. The rule
casts a ray straight into the part from every face to measure the local thickness, checks the
and ends with the settings card from the sheet.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, connected_regions, region_centroid, worst_of
from layerwise.rules.geometry import thickness

MIN_REGION_MM2 = 6.0


def _merge_two_sided(findings: list[Finding]) -> list[Finding]:
    """A thin wall is seen from both of its faces; report it once."""
    out: list[Finding] = []
    for f in findings:
        for g in out:
            same_kind = g.severity == f.severity and g.title.split(" ")[1] == f.title.split(" ")[1]
            if same_kind and g.centroid is not None and f.centroid is not None:
                gap = float(np.linalg.norm(g.centroid - f.centroid))
                if gap <= 2.0 * max(g.extra.get("t_mean", 0), f.extra.get("t_mean", 0)) + 1.0:
                    g.area_mm2 += f.area_mm2
                    g.triangles = np.concatenate([g.triangles, f.triangles])
                    g.centroid = (g.centroid + f.centroid) / 2
                    break
        else:
            out.append(f)
    return out


class SettingsRule(Rule):
    id = "10"
    title = "The 4-5-5 rule - settings finish the job"
    short = "Thin-wall map against the nozzle, floor/roof layers, and the recommended settings card."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        mesh = model.mesh
        lw, lh = profile.line_width_mm, profile.layer_height_mm
        t = thickness(model)
        nz_abs = np.abs(mesh.face_normals[:, 2])
        horizontal = nz_abs > 0.7                      # floors and roofs: judge in layers
        known = ~np.isnan(t)

        cats = np.full(len(mesh.faces), int(Severity.NEUTRAL), dtype=np.int8)
        cats[known] = int(Severity.OK)
        eps = 0.01   # mm: a 1.00 mm floor at 0.2 mm layers is five layers, not 4.999
        wall_fail = known & ~horizontal & (t < 2 * lw - eps)
        wall_warn = known & ~horizontal & (t >= 2 * lw - eps) & (t < 3 * lw - eps)
        slab_fail = known & horizontal & (t < 3 * lh - eps)
        slab_warn = known & horizontal & (t >= 3 * lh - eps) & (t < 5 * lh - eps)
        cats[wall_warn | slab_warn] = int(Severity.WARN)
        cats[wall_fail | slab_fail] = int(Severity.FAIL)

        findings: list[Finding] = []
        specks: list[Finding] = []       # regions too small to list on their own, gathered per kind
        for sev, mask, is_wall in ((Severity.FAIL, wall_fail, True), (Severity.FAIL, slab_fail, False),
                                   (Severity.WARN, wall_warn, True), (Severity.WARN, slab_warn, False)):
            small: list[np.ndarray] = []
            for tris in connected_regions(model, mask):
                area = float(mesh.area_faces[tris].sum())
                if area < MIN_REGION_MM2:
                    small.append(tris)
                    continue
                tmin = float(np.nanmin(t[tris]))
                tmean = float(np.nanmean(t[tris]))
                if is_wall:
                    lines = tmean / lw
                    title = f"Thin wall {tmean:.2f} mm ({lines:.1f} lines)"
                    if sev == Severity.FAIL:
                        detail = (f"{area:.0f} mm² of wall thinner than two {lw:.2f} mm lines. It prints as a single perimeter "
                                  f"with gaps or not at all. Make it at least {2 * lw:.1f} mm, ideally {4 * lw:.1f} mm (4 walls).")
                    else:
                        detail = (f"{area:.0f} mm² of wall between two and three lines: perimeters only, no room for infill. "
                                  f"Fine for a cosmetic wall; a functional one wants {4 * lw:.1f} mm or more.")
                else:
                    layers = tmean / lh
                    title = f"Thin floor/roof {tmean:.2f} mm ({layers:.1f} layers)"
                    if sev == Severity.FAIL:
                        detail = (f"{area:.0f} mm² less than three layers thick at {lh:g} mm. It will show pillowing or holes. "
                                  f"Make it at least {5 * lh:.1f} mm (5 layers) or print with thinner layers.")
                    else:
                        detail = f"{area:.0f} mm² under five layers at {lh:g} mm: prints, but the 4-5-5 card wants five solid layers top and bottom."
                findings.append(Finding(sev, title, detail, centroid=region_centroid(model, tris), triangles=tris,
                                        area_mm2=area, extra={"t_min": tmin, "t_mean": tmean}))
            if small:
                # The faces are coloured, so the list has to own them too or the check fails with nothing to click
                tris = np.concatenate(small)
                area = float(mesh.area_faces[tris].sum())
                kind = "wall" if is_wall else "floor/roof"
                want = f"{2 * lw:.1f} mm" if is_wall else f"{3 * lh:.1f} mm"
                detail = (f"{len(small)} small {kind} spot(s), {area:.1f} mm² in all, each under {MIN_REGION_MM2:g} mm²: "
                          f"thin edges, tips or facets rather than a wall. Usually harmless; the thin faces are coloured. "
                          f"Thicken them past {want} if they matter.")
                specks.append(Finding(sev, f"Small thin {kind} spots ({len(small)})", detail,
                                      centroid=region_centroid(model, tris), triangles=tris, area_mm2=area,
                                      extra={"t_min": float(np.nanmin(t[tris])), "t_mean": float(np.nanmean(t[tris]))}))
        findings = _merge_two_sided(findings) + specks
        findings.sort(key=lambda f: (-int(f.severity), -f.area_mm2))

        # Settings card
        tmin_wall = float(np.nanmin(t[known & ~horizontal])) if (known & ~horizontal).any() else float("nan")
        walls_fit = int(math.floor(tmin_wall / lw)) if not math.isnan(tmin_wall) else 0
        card = Finding(
            Severity.OK, "Settings: 4 · 5 · 5 · 30% for strong parts, 2 · 5 · 3 · 5% for quick prototypes",
            f"Walls · top layers · bottom layers · gyroid infill. At {lw:.2f} mm lines and {lh:g} mm layers that is "
            f"{4 * lw:.1f} mm of perimeter and {5 * lh:.1f} mm of solid top and bottom. "
            + (f"Thinnest wall on this part is {tmin_wall:.2f} mm, room for {walls_fit} line(s)." if walls_fit else "")
            + " Strength lives in the walls, not the infill: add walls before you add infill.",
            centroid=None)
        findings.append(card)

        worst = worst_of(cats)
        n_fail = int((wall_fail | slab_fail).sum() > 0)
        summary = (f"Thin regions found: {float(mesh.area_faces[wall_fail | slab_fail].sum()):.0f} mm² under the minimum, "
                   f"{float(mesh.area_faces[wall_warn | slab_warn].sum()):.0f} mm² marginal. " if n_fail or (wall_warn | slab_warn).any()
                   else "Wall and floor thicknesses are fine. ")
        summary += "See the settings card."
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst,
                          extra={"t_min_wall": tmin_wall})
