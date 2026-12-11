"""MIR helpers for tuple/class match pattern conditions and bindings."""

from __future__ import annotations

from cyc.mir.match_pattern_class_conditions import MatchPatternClassConditionsMixin
from cyc.mir.match_pattern_literal_and_tuple_conditions import (
    MatchPatternLiteralAndTupleConditionsMixin,
)
from cyc.mir.match_pattern_pattern_bindings import MatchPatternPatternBindingsMixin
from cyc.mir.match_pattern_subpattern_conditions import (
    MatchPatternSubpatternConditionsMixin,
)

__all__: list[str] = ["MatchPatternLoweringMixin"]


class MatchPatternLoweringMixin(
    MatchPatternLiteralAndTupleConditionsMixin,
    MatchPatternClassConditionsMixin,
    MatchPatternSubpatternConditionsMixin,
    MatchPatternPatternBindingsMixin,
):
    """Compose match condition evaluation, sub-pattern recursion, and local binding phases."""
