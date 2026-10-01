"""声明 variant 类型推导职责消费的静态宿主能力。"""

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
    """汇总 variant inference 的窄协作边界，不提供运行时实现。"""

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
