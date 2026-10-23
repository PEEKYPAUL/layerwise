"""Scan and fix: turn findings into fixable targets, offer options per target, build candidate solids.

STEP only. Every option is a deterministic OpenCascade operation on the model's B-rep solid (see
docs/ROADMAP.md); there is no learning anywhere in here.
"""
from layerwise.fix.base import (Candidate, FixOption, FixParam, Target, build_candidate, count_flagged,
                                options_for, targets_from)

__all__ = ["Candidate", "FixOption", "FixParam", "Target", "build_candidate", "count_flagged",
           "options_for", "targets_from"]
