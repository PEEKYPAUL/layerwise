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
from layerwise.rules.geometry import cylinders

TILT_HORIZONTAL_DEG = 30.0   # a hole within this many degrees of horizontal has a sagging crown


class HorizontalHoleRule(Rule):
    id = "06"
    title = "Horizontal holes - reshape them"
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
            if tilt_from_horizontal <= TILT_HORIZONTAL_DEG:
                sag = c.diameter * (1 - 0.5 * math.cos(math.radians(tilt_from_horizontal)))
                if c.diameter <= profile.hole_ok_mm:
                    sev = Severity.WARN
                    verdict = (f"Small enough that the sag is tolerable (expect it to print about {0.2 + 0.03 * c.diameter:.1f} mm "
                               f"undersize at the top). If it has to be round and true, ream it or teardrop it.")
                    advice = ("{n} horizontal holes, Ø{lo:.1f} to Ø{hi:.1f}. Small enough that the sag is tolerable (expect them "
                              "to print a few tenths undersize at the top). Where one has to be round and true, ream it or teardrop it.")
                else:
                    sev = Severity.FAIL
                    n_bad += 1
                    verdict = (f"The crown is a {c.diameter:.0f} mm circular bridge: it will sag and the hole prints "
                               f"undersize and rough. Teardrop it (45° apex) or diamond it, or orient the hole vertical.")
                    advice = ("{n} horizontal holes, Ø{lo:.1f} to Ø{hi:.1f}. Each crown is a circular bridge: they will sag and "
                              "print undersize and rough. Teardrop them (45° apex) or diamond them, or orient the holes vertical.")
                title = f"Ø{c.diameter:.1f} horizontal hole, axis along {axis_name}"
                detail = f"{c.length:.0f} mm long. {verdict}"
                kind, group = "horizontal hole", "{n} horizontal holes, Ø{lo:.1f} to Ø{hi:.1f}"
            else:
                sev = Severity.OK
                title = f"Ø{c.diameter:.1f} vertical hole"
                detail = f"{c.length:.0f} mm deep, axis along {axis_name}. Prints round; expect it slightly undersize, model +0.2 mm for a clearance fit."
                kind, group = "vertical hole", "{n} vertical holes, Ø{lo:.1f} to Ø{hi:.1f}"
                advice = "They print round; expect them slightly undersize, model +0.2 mm for a clearance fit."
            cats[c.tris] = int(sev)
            findings.append(Finding(sev, title, detail, centroid=c.center.copy(), triangles=c.tris, lines=line, area_mm2=c.area,
                                    kind=kind, value=float(c.diameter), group=group, advice=advice))

        findings.sort(key=lambda f: (-int(f.severity), -f.area_mm2))
        worst = worst_of(cats)
        n_holes = len(findings)
        n_horiz = sum(1 for f in findings if f.severity != Severity.OK)
        if n_holes == 0:
            summary = "No round holes found."
        elif n_horiz == 0:
            summary = f"{n_holes} hole(s), all vertical. They print round."
        else:
            summary = f"{n_horiz} of {n_holes} hole(s) run horizontal; {n_bad} over Ø{profile.hole_ok_mm:.0f} mm will sag. Teardrop or diamond them."
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst)
