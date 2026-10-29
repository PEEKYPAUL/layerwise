"""Rule 06: horizontal holes, reshape them.

A round hole with a horizontal axis has a crown that is a circular bridge: the top sags, the hole
prints undersize and rough. A teardrop (45 degree apex) or a diamond is self-supporting. Vertical
holes print round and are listed as OK so you can see they were recognised.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, worst_of
from layerwise.rules.geometry import cylinders, slots

TILT_HORIZONTAL_DEG = 30.0   # a hole within this many degrees of horizontal has a sagging crown


class HorizontalHoleRule(Rule):
    id = "06"
    title = "Horizontal holes"
    short = "Round holes with a horizontal axis sag at the crown; teardrop or diamond them."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        mesh = model.mesh
        cats = np.full(len(mesh.faces), int(Severity.NEUTRAL), dtype=np.int8)
        findings: list[Finding] = []
        n_bad = 0
        for c in cylinders(model):
            if not c.is_hole:
                continue
            tilt_from_horizontal = math.degrees(math.asin(min(abs(float(c.axis[2])), 1.0)))
            axis_name = "XYZ"[int(np.argmax(np.abs(c.axis)))]
            line = np.array([[c.center - c.axis * c.length / 2, c.center + c.axis * c.length / 2]])
            fix: dict | None = None
            if tilt_from_horizontal <= TILT_HORIZONTAL_DEG:
                # What Scan and fix needs to re-cut this hole (see layerwise/fix/holes.py)
                fix = {"axis": c.axis.copy(), "center": c.center.copy(), "radius": float(c.radius), "length": float(c.length)}
                sag = c.diameter * (1 - 0.5 * math.cos(math.radians(tilt_from_horizontal)))
                if c.diameter <= profile.hole_ok_mm:
                    sev = Severity.WARN
                    verdict = (f"Small enough to tolerate the sag, about {0.2 + 0.03 * c.diameter:.1f} mm undersize at the top. "
                               f"Ream it or teardrop it if it must be true.")
                    advice = ("Small enough to tolerate the sag, a few tenths undersize at the top. "
                              "Ream or teardrop any that must be true.")
                else:
                    sev = Severity.FAIL
                    n_bad += 1
                    verdict = (f"The crown is a {c.diameter:.0f} mm circular bridge: it will sag. "
                               f"Teardrop it (45° apex), diamond it, or turn it vertical.")
                    advice = "Each crown is a circular bridge: they will sag. Teardrop them (45° apex), diamond them, or turn them vertical."
                title = f"Ø{c.diameter:.1f} horizontal hole, axis along {axis_name}"
                detail = f"{c.length:.0f} mm long. {verdict}"
                kind, group = "horizontal hole", "{n} horizontal holes, Ø{lo:.1f} to Ø{hi:.1f}"
            else:
                sev = Severity.OK
                title = f"Ø{c.diameter:.1f} vertical hole"
                detail = f"{c.length:.0f} mm deep. Prints round; model +0.2 mm for a clearance fit."
                kind, group = "vertical hole", "{n} vertical holes, Ø{lo:.1f} to Ø{hi:.1f}"
                advice = "They print round; model +0.2 mm for a clearance fit."
            cats[c.tris] = int(sev)
            findings.append(Finding(sev, title, detail, centroid=c.center.copy(), triangles=c.tris, lines=line, area_mm2=c.area,
                                    kind=kind, value=float(c.diameter), group=group, advice=advice,
                                    extra={"fix": fix} if fix else {}))

        # Slots: an obround's rounded ends are crowns like a hole of the slot's width (its flat top is a bridge)
        n_slots = 0
        for s in slots(model):
            n_slots += 1
            tilt_from_horizontal = math.degrees(math.asin(min(abs(float(s.axis[2])), 1.0)))
            axis_name = "XYZ"[int(np.argmax(np.abs(s.axis)))]
            line = np.array([[s.center - s.axis * s.length / 2, s.center + s.axis * s.length / 2]])
            fix = None
            # A crown is any part of an arc facing down flatter than 45°; a teardropped slot has none left
            crown = bool((mesh.face_normals[s.tris][:, 2] < -math.cos(math.radians(45.0))).any())
            if tilt_from_horizontal <= TILT_HORIZONTAL_DEG and not crown:
                sev = Severity.OK
                title = f"{s.width:.1f} x {s.long:.1f} mm horizontal slot, ends self-supporting"
                detail = f"{s.length:.0f} mm long. Its rounded ends never lean past 45°: nothing to sag."
                kind, group = "horizontal slot", "{n} horizontal slots, {lo:.1f} to {hi:.1f} mm wide, ends self-supporting"
                advice = "Their rounded ends never lean past 45°: nothing to sag."
            elif tilt_from_horizontal <= TILT_HORIZONTAL_DEG:
                fix = {"axis": s.axis.copy(), "center": s.center.copy(), "radius": float(s.radius), "length": float(s.length),
                       "across": s.across.copy(), "spacing": float(s.spacing)}
                if s.width <= profile.hole_ok_mm:
                    sev = Severity.WARN
                    verdict = "Small enough to tolerate the sag at its rounded ends. Teardrop them if the slot must be true."
                    advice = "Small enough to tolerate the sag at their rounded ends. Teardrop any that must be true."
                else:
                    sev = Severity.FAIL
                    n_bad += 1
                    verdict = (f"Each rounded end is a {s.width:.0f} mm crown: it will sag. Teardrop the ends (45° to the "
                               f"flat top), or turn the slot vertical.")
                    advice = "Their rounded ends are crowns: they will sag. Teardrop the ends or turn the slots vertical."
                title = f"{s.width:.1f} x {s.long:.1f} mm horizontal slot, axis along {axis_name}"
                detail = f"{s.length:.0f} mm long. {verdict}"
                kind, group = "horizontal slot", "{n} horizontal slots, {lo:.1f} to {hi:.1f} mm wide"
            else:
                sev = Severity.OK
                title = f"{s.width:.1f} x {s.long:.1f} mm vertical slot"
                detail = f"{s.length:.0f} mm deep. Prints true; model +0.2 mm for a clearance fit."
                kind, group = "vertical slot", "{n} vertical slots, {lo:.1f} to {hi:.1f} mm wide"
                advice = "They print true; model +0.2 mm for a clearance fit."
            cats[s.tris] = int(sev)
            findings.append(Finding(sev, title, detail, centroid=s.center.copy(), triangles=s.tris, lines=line, area_mm2=s.area,
                                    kind=kind, value=float(s.width), group=group, advice=advice,
                                    extra={"fix": fix} if fix else {}))

        findings.sort(key=lambda f: (-int(f.severity), -f.area_mm2))
        worst = worst_of(cats)
        n_holes = len(findings)
        n_horiz = sum(1 for f in findings if f.severity != Severity.OK)
        what = "hole(s)" if n_slots == 0 else f"hole(s) and slot(s)"
        if n_holes == 0:
            summary = "No round holes found."
        elif n_horiz == 0 and n_slots == 0:
            summary = f"{n_holes} hole(s), all vertical. They print round."
        elif n_horiz == 0:
            summary = f"{n_holes} {what}, none with a crown to sag. They print true."
        else:
            summary = f"{n_horiz} of {n_holes} {what} run horizontal; {n_bad} over {profile.hole_ok_mm:.0f} mm wide will sag."
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst)
