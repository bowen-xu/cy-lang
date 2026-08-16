"""声明语义推断职责共用的最小静态宿主能力。"""

from typing import overload

from cyc.hir.expression_nodes import HirExpression
from cyc.hir.type_nodes import HirType

__all__: list[str] = ["SemanticInferenceHostBase"]


class SemanticInferenceHostBase:
    """声明多个语法职责共同消费的语义推断入口。"""

    def _check_assignable(self, declared: HirType, inferred: HirType) -> None: ...
    def _infer_expr(self, expr: HirExpression) -> None: ...
    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...
    @overload
    def _resolve_type(self, typ: None) -> None: ...
