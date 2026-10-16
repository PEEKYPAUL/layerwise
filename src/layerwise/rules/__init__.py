from layerwise.rules import placeholders as _p
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity
from layerwise.rules.r01_overhang import OverhangRule

ALL_RULES: list[Rule] = [
    OverhangRule(),
    _p.BridgingRule(),
    _p.ChamferVsFilletRule(),
    _p.EdgeBreakRule(),
    _p.DraftAngleRule(),
    _p.HorizontalHoleRule(),
    _p.CounterboreRule(),
    _p.SupportsRule(),
    _p.OrientationRule(),
    _p.SettingsRule(),
]

__all__ = ["ALL_RULES", "Finding", "PrinterProfile", "Rule", "RuleResult", "Severity", "OverhangRule"]
