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
from layerwise.rules.geometry import cylinders, thickness_in_plane, thickness_vertical, support_bodies

MIN_REGION_MM2 = 6.0
DUST_MM2 = 0.05       # a thin region under this area is not listed or coloured at all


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
    title = "The 4-5-5 strength check"
    short = "Thin-wall map against the nozzle, floor/roof layers, and the recommended settings card."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        mesh = model.mesh
        lw, lh = profile.line_width_mm, profile.layer_height_mm
        # Two measures, as the printer sees them: walls in the layer plane (what the perimeters have to fit
        # into), floors and roofs straight up or down (how many layers stack). A sloped face can be both.
        tw = thickness_in_plane(model)
        tl = thickness_vertical(model)
        wall_known = ~np.isnan(tw)
        slab_known = ~np.isnan(tl)
        # a support body (a block stood under a face, a layer clear of it: check 08) is thrown away after the
        # print: it only has to stand, so it is not measured for strength
        part = ~support_bodies(model)
        wall_known &= part
        slab_known &= part
        known = wall_known | slab_known

        cats = np.full(len(mesh.faces), int(Severity.NEUTRAL), dtype=np.int8)
        cats[known] = int(Severity.OK)
        eps = 0.01   # mm: a 1.00 mm floor at 0.2 mm layers is five layers, not 4.999
        wall_fail = wall_known & (tw < 2 * lw - eps)
        wall_warn = wall_known & (tw >= 2 * lw - eps) & (tw < 3 * lw - eps)
        slab_fail = slab_known & (tl < 3 * lh - eps)
        slab_warn = slab_known & (tl >= 3 * lh - eps) & (tl < 5 * lh - eps)
        # A thin "region" smaller than a twentieth of a square millimetre is dust: a 0.45 mm line laid for its own
        # width covers four times that. Where a fused wedge stops 0.05 mm short of the end of its edge, the corner
        # left standing reads as two thin spots of 0.01 mm² between them and turned the whole check red.
        for mask in (wall_fail, slab_fail, wall_warn, slab_warn):
            for tris in connected_regions(model, mask):
                if float(mesh.area_faces[tris].sum()) < DUST_MM2:
                    mask[tris] = False
        cats[wall_warn | slab_warn] = int(Severity.WARN)
        cats[wall_fail | slab_fail] = int(Severity.FAIL)
        thin_fail_all = wall_fail | slab_fail      # kept for the summary: the lip pass below carves faces out
        thin_warn_all = wall_warn | slab_warn

        # A hole that breaks out through a sloped face leaves a tapering lip between the hole and the outside.
        # In the layer plane that lip is a thin wall for a millimetre or so of height. Report it per hole, with
        # the right advice, instead of as a scatter of thin-wall slivers.
        lip_faces = np.zeros(len(mesh.faces), dtype=bool)
        lips: list[Finding] = []
        thin_wall = wall_fail | wall_warn
        if thin_wall.any():
            cen = mesh.triangles_center
            for cyl in cylinders(model):
                if not cyl.is_hole:
                    continue
                rel = cen - cyl.center
                along = rel @ cyl.axis
                radial = np.linalg.norm(rel - np.outer(along, cyl.axis), axis=1)
                near = thin_wall & ~lip_faces & (radial <= cyl.radius + 3 * lw + 0.2) & (np.abs(along) <= cyl.length / 2 + 1.0)
                if not near.any():
                    continue
                tris = np.flatnonzero(near)
                area = float(mesh.area_faces[tris].sum())
                if area < 1.0:
                    continue
                lip_faces[tris] = True
                fail_area = float(mesh.area_faces[tris[wall_fail[tris]]].sum())
                sev = Severity.FAIL if fail_area >= 1.0 else Severity.WARN
                tmin = float(np.nanmin(tw[tris]))
                tmean = float(np.nanmean(tw[tris]))
                height = float(np.ptp(cen[tris][:, 2]))
                detail = (f"{area:.0f} mm² between this Ø{cyl.diameter:.1f} hole and the face it breaks through is under "
                          f"{3 * lw:.1f} mm (thinnest {tmin:.2f} mm). Easy to chip. Move the hole inboard or add a boss.")
                lips.append(Finding(sev, f"Thin lip where a Ø{cyl.diameter:.1f} hole breaks out ({tmean / lw:.1f} lines)", detail,
                                    centroid=region_centroid(model, tris), triangles=tris, area_mm2=area,
                                    extra={"t_min": tmin, "t_mean": tmean},
                                    kind="thin lip", value=float(cyl.diameter),
                                    group="{n} thin lips where Ø{lo:.1f} to Ø{hi:.1f} holes break out",
                                    advice=(f"{{area:.0f}} mm² in all between these holes and the faces they break through is under "
                                            f"{3 * lw:.1f} mm. Easy to chip. Move the holes inboard or add bosses.")))
            wall_fail = wall_fail & ~lip_faces
            wall_warn = wall_warn & ~lip_faces

        findings: list[Finding] = []
        specks: list[Finding] = []       # regions too small to list on their own, gathered per kind
        for sev, mask, is_wall in ((Severity.FAIL, wall_fail, True), (Severity.FAIL, slab_fail, False),
                                   (Severity.WARN, wall_warn, True), (Severity.WARN, slab_warn, False)):
            small: list[np.ndarray] = []
            t = tw if is_wall else tl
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
                    kind, group = "thin wall", "{n} thin walls, {lo:.2f} to {hi:.2f} mm"
                    if sev == Severity.FAIL:
                        detail = (f"{area:.0f} mm² thinner than two {lw:.2f} mm lines: prints as one perimeter with gaps. "
                                  f"Make it at least {2 * lw:.1f} mm, ideally {4 * lw:.1f} mm.")
                        advice = (f"{{area:.0f}} mm² in {{n}} places thinner than two {lw:.2f} mm lines: prints as one perimeter with "
                                  f"gaps. Make them at least {2 * lw:.1f} mm, ideally {4 * lw:.1f} mm.")
                    else:
                        detail = (f"{area:.0f} mm² at two to three lines: perimeters only, no infill. Fine if cosmetic; "
                                  f"{4 * lw:.1f} mm or more if it carries load.")
                        advice = (f"{{area:.0f}} mm² in {{n}} places at two to three lines: perimeters only, no infill. Fine if "
                                  f"cosmetic; {4 * lw:.1f} mm or more if they carry load.")
                else:
                    layers = tmean / lh
                    title = f"Thin floor/roof {tmean:.2f} mm ({layers:.1f} layers)"
                    kind, group = "thin floor/roof", "{n} thin floors/roofs, {lo:.2f} to {hi:.2f} mm"
                    if sev == Severity.FAIL:
                        detail = (f"{area:.0f} mm² under three layers at {lh:g} mm: pillowing or holes. "
                                  f"Make it {5 * lh:.1f} mm (5 layers).")
                        advice = (f"{{area:.0f}} mm² in {{n}} places under three layers at {lh:g} mm: pillowing or holes. "
                                  f"Make them {5 * lh:.1f} mm (5 layers).")
                    else:
                        detail = f"{area:.0f} mm² under five layers at {lh:g} mm. Prints; the card wants five."
                        advice = f"{{area:.0f}} mm² in {{n}} places under five layers at {lh:g} mm. They print; the card wants five."
                findings.append(Finding(sev, title, detail, centroid=region_centroid(model, tris), triangles=tris,
                                        area_mm2=area, extra={"t_min": tmin, "t_mean": tmean},
                                        kind=kind, value=tmean, group=group, advice=advice))
            if small:
                # The faces are coloured, so the list has to own them too or the check fails with nothing to click
                tris = np.concatenate(small)
                area = float(mesh.area_faces[tris].sum())
                kind = "wall" if is_wall else "floor/roof"
                want = f"{2 * lw:.1f} mm" if is_wall else f"{3 * lh:.1f} mm"
                detail = (f"{len(small)} small {kind} spot(s), {area:.1f} mm² in all: thin edges or tips, usually harmless. "
                          f"Thicken past {want} if they matter.")
                specks.append(Finding(sev, f"Small thin {kind} spots ({len(small)})", detail,
                                      centroid=region_centroid(model, tris), triangles=tris, area_mm2=area,
                                      extra={"t_min": float(np.nanmin(t[tris])), "t_mean": float(np.nanmean(t[tris]))}))
        findings = _merge_two_sided(findings) + lips + specks
        findings.sort(key=lambda f: (-int(f.severity), -f.area_mm2))

        # Settings card
        finite = wall_known & np.isfinite(tw)
        tmin_wall = float(np.nanmin(tw[finite])) if finite.any() else float("nan")
        walls_fit = int(math.floor(tmin_wall / lw)) if math.isfinite(tmin_wall) else 0
        card = Finding(
            Severity.OK, "Settings: 4 · 5 · 5 · 30% for strong parts, 2 · 5 · 3 · 5% for quick prototypes",
            f"Walls · top · bottom · infill. At {lw:.2f} mm lines and {lh:g} mm layers: {4 * lw:.1f} mm of walls, "
            f"{5 * lh:.1f} mm solid top and bottom. "
            + (f"Thinnest wall here {tmin_wall:.2f} mm, room for {walls_fit} line(s). " if walls_fit else "")
            + "Strength is in the walls, not the infill.",
            centroid=None)
        findings.append(card)

        worst = worst_of(cats)
        lip_note = f" {len(lips)} hole lip(s)." if lips else ""
        summary = (f"Thin regions: {float(mesh.area_faces[thin_fail_all].sum()):.0f} mm² under the minimum, "
                   f"{float(mesh.area_faces[thin_warn_all].sum()):.0f} mm² marginal.{lip_note}" if thin_fail_all.any() or thin_warn_all.any()
                   else "Walls and floors are thick enough.")
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst,
                          extra={"t_min_wall": tmin_wall})
