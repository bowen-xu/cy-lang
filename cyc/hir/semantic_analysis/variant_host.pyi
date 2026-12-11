"""Declare static host capabilities consumed by the variant type inference role."""

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirType,
)
from cyc.hir.semantic_analysis.type_check_host import TypeCheckMixinBase

__all__: list[str] = ["VariantTypeSupportHost"]


class VariantTypeSupportHost(TypeCheckMixinBase):
    """Summarize the narrow collaboration boundary for variant inference without runtime implementation."""

    def _bind_cref_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression: ...
    def _check_call_kwargs(self, func: HirFunction, call: HirCall) -> None: ...
    def _check_interface_call_args_closed_abi(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None: ...
    def _coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression: ...
    def _coerce_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None: ...
    def _coerce_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression: ...
    def _resolve_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None: ...
