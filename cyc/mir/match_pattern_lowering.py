"""MIR helpers for tuple/class match pattern conditions and bindings."""

from __future__ import annotations

from cyc.hir.class_layout import class_base_field_offset
from cyc.hir.match_patterns import (
    tuple_pattern_fixed_element_indexes,
    tuple_pattern_matching_tuple_members,
    tuple_pattern_matches_arity,
    tuple_pattern_rest_index,
    tuple_pattern_rest_type,
)
from cyc.hir.nodes import (
    HirBinOp,
    HirCrefType,
    HirExpression,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirTupleType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

from ._match_pattern_literal_and_tuple_conditions import _MatchPatternLiteralAndTupleConditions
from ._match_pattern_class_conditions import _MatchPatternClassConditions
from ._match_pattern_subpattern_conditions import _MatchPatternSubpatternConditions
from ._match_pattern_pattern_bindings import _MatchPatternPatternBindings

__all__: list[str] = ["MatchPatternLoweringMixin"]


class MatchPatternLoweringMixin(
    _MatchPatternLiteralAndTupleConditions,
    _MatchPatternClassConditions,
    _MatchPatternSubpatternConditions,
    _MatchPatternPatternBindings,
):
    """组合 match 条件计算、子模式递归与局部绑定阶段。"""
