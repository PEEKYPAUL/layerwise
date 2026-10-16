"""Rules 02 to 10 from the cheat sheet, registered now so the panel shows the full set.

Each one is replaced by a real implementation in its own module as it lands.
"""
from __future__ import annotations

from layerwise.rules.base import Rule


class BridgingRule(Rule):
    id = "02"
    title = "Bridging - anchored both ends"
    short = "Finds flat undersides, measures the span, and checks both ends are anchored."


class ChamferVsFilletRule(Rule):
    id = "03"
    title = "Chamfers beat fillets underneath"
    short = "Concave curved faces facing down need support; a 45° chamfer in the same place does not."


class EdgeBreakRule(Rule):
    id = "04"
    title = "Where fillets win - 0.4 mm edge break"
    short = "Advisory: sharp outer and top edges that a 0.4 mm fillet would finish."


class DraftAngleRule(Rule):
    id = "05"
    title = "Draft angles - leave them out"
    short = "Faces tilted 1° to 5° off vertical, usually carried over from a moulding design."


class HorizontalHoleRule(Rule):
    id = "06"
    title = "Horizontal holes - reshape them"
    short = "Round holes with a horizontal axis sag at the crown; teardrop or diamond them."


class CounterboreRule(Rule):
    id = "07"
    title = "Recessed holes - two 0.2 mm steps"
    short = "Flat ceilings over a hole; model the two-step bridge so the hole lands on solid layers."


class SupportsRule(Rule):
    id = "08"
    title = "Custom supports - 0.2 mm breakaway gap"
    short = "Shows where support is unavoidable, estimates its volume, and flags trapped pockets."


class OrientationRule(Rule):
    id = "09"
    title = "Orientation decides strength"
    short = "Scores candidate orientations for support volume and layer direction against the load."


class SettingsRule(Rule):
    id = "10"
    title = "The 4-5-5 rule - settings finish the job"
    short = "Thin-wall map against the nozzle, minimum feature size, and the recommended settings card."
