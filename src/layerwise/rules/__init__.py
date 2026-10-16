from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity
from layerwise.rules.r01_overhang import OverhangRule
from layerwise.rules.r02_bridging import BridgingRule
from layerwise.rules.r03_fillets import ChamferVsFilletRule
from layerwise.rules.r04_edge_break import EdgeBreakRule
from layerwise.rules.r05_draft import DraftAngleRule
from layerwise.rules.r06_holes import HorizontalHoleRule
from layerwise.rules.r07_counterbore import CounterboreRule
from layerwise.rules.r08_supports import SupportsRule
from layerwise.rules.r09_orientation import OrientationRule
from layerwise.rules.r10_settings import SettingsRule

ALL_RULES: list[Rule] = [
    OverhangRule(),
    BridgingRule(),
    ChamferVsFilletRule(),
    EdgeBreakRule(),
    DraftAngleRule(),
    HorizontalHoleRule(),
    CounterboreRule(),
    SupportsRule(),
    OrientationRule(),
    SettingsRule(),
]

__all__ = ["ALL_RULES", "Finding", "PrinterProfile", "Rule", "RuleResult", "Severity"]
