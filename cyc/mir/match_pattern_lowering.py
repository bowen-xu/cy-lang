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
    """组合 match 条件计算、子模式递归与局部绑定阶段。"""
