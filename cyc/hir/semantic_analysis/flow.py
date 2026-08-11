"""Control-flow state handling for HIR type inference."""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.features.exceptions import exception_record_value_type
from cyc.hir.nodes import (
    HirBinOp,
    HirBreak,
    HirContinue,
    HirFor,
    HirIf,
    HirIsinstance,
    HirMatch,
    HirPrimitiveType,
    HirCrefType,
    HirRefType,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirTupleType,
    HirUnionType,
    HirUnresolvedType,
    HirUnaryOp,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    HirWhile,
    PrimitiveKind,
)
from cyc.hir.match_narrowing import match_narrowing_key
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, eval_const_expr
from cyc.hir.semantic_analysis.match_flow import MatchFlowInferenceMixin

from ._flow_inference_state_and_if import _FlowInferenceStateAndIf
from ._flow_inference_loop_break_states import _FlowInferenceLoopBreakStates
from ._flow_inference_reachability import _FlowInferenceReachability
from ._flow_inference_for_and_try import _FlowInferenceForAndTry

__all__: list[str] = ["FlowInferenceMixin"]


class FlowInferenceMixin(
    _FlowInferenceStateAndIf,
    _FlowInferenceLoopBreakStates,
    _FlowInferenceReachability,
    _FlowInferenceForAndTry,
    MatchFlowInferenceMixin,
):
    """组合 flow 状态、分支、循环、可达性与 try 推导阶段。"""
