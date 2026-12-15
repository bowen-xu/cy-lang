"""Declare static host capabilities consumed by the for-loop inference responsibility."""

from typing import override

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirStatement,
    HirTupleType,
    HirType,
)
from cyc.hir.semantic_analysis.function_context_host import FunctionInferenceHost

__all__: list[str] = ["LoopInferenceHost"]


class LoopInferenceHost(FunctionInferenceHost):
    """Aggregate narrow collaboration boundaries for loop inference without providing runtime implementations."""

    _type_error_cls: type[Exception]

    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression: ...
    @override
    def _infer_stmt(self, stmt: HirStatement) -> None: ...
    def _mark_ref_reassigned(self, name: str) -> None: ...
    def _sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None: ...
    def _iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None: ...
    def _iterator_protocol_for_dispatch(
        self, typ: HirType, iter_method: HirFunction, next_method: HirFunction
    ) -> tuple[HirFunction, HirFunction | None]: ...
    def _sequence_item_type(self, return_type: HirType | None) -> HirType: ...
    def _tuple_iter_value_type(self, typ: HirTupleType) -> HirType: ...
    def _resolve_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None: ...
    def _is_supported_for_iterable_type(self, typ: HirType) -> bool: ...
