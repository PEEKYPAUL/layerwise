"""Rule 07: recessed holes, two 0.2 mm steps.

A counterbore that opens downwards leaves a flat ring (the shoulder) hanging over the smaller hole.
That ring is a bridge across a circle, so the hole above lands on sagging lines: a FAIL until the
model is fixed. The fix is in the model: bridge the counterbore with one 0.2 mm layer across one
way, then a second 0.2 mm layer across the other way, so the hole starts on solid material. Zero
support.

Detection: a flat ceiling whose boundary touches a vertical round hole. Then, which of the two it is
(Paul's sample part, 22/10/2026, had the two steps modelled and still came up red):
- a ring shoulder wraps the WHOLE hole (its boundary borders 360° of the circumference): FAIL;
- a modelled step borders only part of the hole, because the slot or the square breaks the ring, and
  rule 02's boundary walk sees it as a bridge anchored both ends. That is the fix done right: WARN up
  to the profile's clean bridge span (20 mm), FAIL beyond it, with the span in the text.
"""
from __future__ import annotations

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, worst_of
from layerwise.rules.geometry import ceilings, cylinders

RING_MIN_DEG = 300.0        # a ceiling bordering this much of a hole's rim wraps it: a shoulder, not a step
_BIN_DEG = 10.0


def rim_coverage_deg(mesh, hole, hole_tris: np.ndarray) -> float:
    """How much of the hole's circumference the given hole triangles cover, in degrees (10° bins)."""
    if len(hole_tris) == 0:
        return 0.0
    c = mesh.triangles_center[hole_tris] - hole.center
    ax = hole.axis / max(np.linalg.norm(hole.axis), 1e-12)
    c = c - np.outer(c @ ax, ax)                                   # project into the cross-section plane
    u = np.array([1.0, 0.0, 0.0]) if abs(ax[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = u - (u @ ax) * ax
    u /= np.linalg.norm(u)
    v = np.cross(ax, u)
    ang = np.degrees(np.arctan2(c @ v, c @ u))
    bins = np.unique(np.floor((ang + 180.0) / _BIN_DEG).astype(int))
    return float(len(bins) * _BIN_DEG)


class CounterboreRule(Rule):
    id = "07"
    title = "Recessed holes - two 0.2 mm steps"
    short = "Flat ceilings over a hole; model the two-step bridge so the hole lands on solid layers."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        mesh = model.mesh
        cats = np.full(len(mesh.faces), int(Severity.NEUTRAL), dtype=np.int8)
        findings: list[Finding] = []
        holes = [c for c in cylinders(model) if c.is_hole and c.vertical]
        if not holes:
            return RuleResult(self.id, "No vertical holes, so no counterbores to check.", cats, [], Severity.OK)
        owner = np.full(len(mesh.faces), -1, dtype=np.int64)
        for i, c in enumerate(holes):
            owner[c.tris] = i
        adj = mesh.face_adjacency
        lh = profile.layer_height_mm
        ok_mm = profile.bridge_ok_mm
        limit_mm = profile.bridge_limit_mm
        n_ring = n_step = 0
        for cl in ceilings(model):
            inset = np.zeros(len(mesh.faces), dtype=bool)
            inset[cl.tris] = True
            rows = inset[adj[:, 0]] ^ inset[adj[:, 1]]
            others = np.where(inset[adj[rows, 0]], adj[rows, 1], adj[rows, 0])
            touched = np.unique(owner[others])
            touched = touched[touched >= 0]
            if len(touched) == 0:
                continue
            attached = [holes[i] for i in touched]
            coverage = {int(i): rim_coverage_deg(mesh, holes[i], others[owner[others] == i]) for i in touched}
            # the small hole continues above the shoulder, the bore (if recognised) sits below it
            above = [h for h in attached if h.center[2] > cl.z]
            below = [h for h in attached if h.center[2] <= cl.z]
            small = min(above, key=lambda h: h.radius) if above else min(attached, key=lambda h: h.radius)
            bore = max(below, key=lambda h: h.radius) if below else None
            bore_txt = f"Ø{bore.diameter:.1f} x {bore.length:.1f} mm deep counterbore" if bore else "recess"
            wraps = max(coverage.values()) >= RING_MIN_DEG
            is_step = (not wraps) and cl.kind == "bridge" and cl.span is not None

            if is_step:
                span = float(cl.span)
                n_step += 1
                if cl.corner:
                    # the four fillers where the round hole lands on the square: short corner bridges whose
                    # inner edge becomes the hole's first layer, so it comes out a little rough (amber, Paul 22/10)
                    sev = Severity.WARN if span <= limit_mm else Severity.FAIL
                    cats[cl.tris] = int(sev)
                    findings.append(Finding(
                        sev, f"Corner filler under the Ø{small.diameter:.1f} hole, {span:.0f} mm",
                        f"Where the round hole lands on the square step, this {cl.area:.0f} mm² corner at Z {cl.z:.1f} is "
                        f"anchored on the two square edges and bridges {span:.0f} mm between them. It prints, but its "
                        f"inner edge is the hole's first layer, so expect that edge a little rough. Normal for the two-step "
                        f"fix; nothing to change.",
                        centroid=cl.centroid, triangles=cl.tris, area_mm2=cl.area,
                        kind="hole corner filler", value=span,
                        group="{n} corner fillers under the hole, {lo:.0f} to {hi:.0f} mm",
                        advice=("Where the round hole lands on the square step, each corner ({area:.0f} mm² in all) is anchored "
                                "on the two square edges and bridges between them. They print, but their inner edges are the "
                                "hole's first layer, so expect that edge a little rough. Normal for the two-step fix; "
                                "nothing to change.")))
                    continue
                if span <= ok_mm:
                    sev = Severity.OK
                    verdict = f"Under {ok_mm:.0f} mm it prints clean."
                elif span <= limit_mm:
                    sev = Severity.WARN
                    verdict = (f"Over the {ok_mm:.0f} mm clean limit: it may sag unless the material and the bridging "
                               f"settings are tuned for it. Shorten the span, or add a middle step.")
                else:
                    sev = Severity.FAIL
                    verdict = (f"Over {limit_mm:.0f} mm it will droop or fall. Shorten the span, or add a middle step.")
                cats[cl.tris] = int(sev)
                findings.append(Finding(
                    sev, f"Ø{small.diameter:.1f} hole bridged in steps, {span:.0f} mm span",
                    f"The {bore_txt} opens downwards and its shoulder is modelled as bridging steps, the two-step fix. "
                    f"This {cl.area:.0f} mm² step at Z {cl.z:.1f} spans {span:.0f} mm anchored both ends. " + verdict,
                    centroid=cl.centroid, triangles=np.concatenate([cl.tris, small.tris]), area_mm2=cl.area,
                    kind="bridged step", value=span,
                    group="{n} hole steps bridged, {lo:.0f} to {hi:.0f} mm spans",
                    advice=(f"Their counterbores open downwards and the shoulders are modelled as bridging steps, the two-step "
                            f"fix ({{area:.0f}} mm² in all). Each step is anchored both ends. " + verdict)))
                continue

            n_ring += 1
            cats[cl.tris] = int(Severity.FAIL)
            findings.append(Finding(
                Severity.FAIL,
                f"Counterbore shoulder over a Ø{small.diameter:.1f} hole",
                f"The {bore_txt} opens downwards, so its {cl.area:.0f} mm² shoulder at Z {cl.z:.1f} is a circular bridge and the "
                f"Ø{small.diameter:.1f} hole above it starts on sagging lines. Model two steps: a {lh:g} mm layer bridging one way "
                f"leaving a slot the width of the hole, then a {lh:g} mm layer bridging the other way leaving a square, and the "
                f"round hole lands on solid layers. Zero support. (Or print it the other way up.)",
                centroid=cl.centroid, triangles=np.concatenate([cl.tris, small.tris]), area_mm2=cl.area,
                kind="counterbore shoulder", value=float(small.diameter),
                group="{n} counterbore shoulders, over Ø{lo:.1f} to Ø{hi:.1f} holes",
                advice=(f"Their counterbores open downwards, so each shoulder ({{area:.0f}} mm² in all) is a circular bridge and the "
                        f"hole above it starts on sagging lines. Model two steps in each: a {lh:g} mm layer bridging one way "
                        f"leaving a slot the width of the hole, then a {lh:g} mm layer bridging the other way leaving a square, "
                        f"and the round hole lands on solid layers. Zero support. (Or print it the other way up.)")))

        worst = worst_of(cats)
        if n_ring:
            summary = (f"{n_ring} counterbore(s) open downwards: the shoulder sags into the hole. Model the two "
                       f"{lh:g} mm bridging steps.")
            if n_step:
                summary += f" {n_step} step(s) elsewhere are bridged."
        elif n_step:
            long = sum(1 for f in findings if f.severity != Severity.OK and f.kind == "bridged step")
            corners = sum(1 for f in findings if f.kind == "hole corner filler")
            summary = (f"{n_step} hole step(s) bridged in the model, the two-step fix. Spans under {ok_mm:.0f} mm print clean"
                       + (f"; {long} over that may sag" if long else "")
                       + (f"; {corners} corner filler(s) print a little rough." if corners else "."))
        else:
            summary = f"{len(holes)} vertical hole(s), no downward-facing counterbore shoulders. Fine."
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst)
