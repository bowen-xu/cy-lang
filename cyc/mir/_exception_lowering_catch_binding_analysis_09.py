"""Exception lowering 的 catch_binding_analysis 职责分片 9。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAttr,
    HirExpression,
    HirIsinstance,
    HirLiteral,
    HirNameRef,
    HirTypeExpr,
    direct_hir_children,
)

class _ExceptionLoweringCatchBindingAnalysis09:
    """封装 catch_binding_analysis 相关的 zero-cost EH 行为。"""

    def _expr_contains_record_payload_field(
        self,
        expr,
        names: set[str],
        *,
        container_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirExpression):
            return False
        if self._expr_is_record_payload_attr(names, expr, container_names=container_names):
            return True
        return any(
            self._expr_contains_record_payload_field(
                child,
                names,
                container_names=container_names,
            )
            for child in direct_hir_children(expr)
            if isinstance(child, HirExpression)
        )

    def _expr_is_record_payload_attr(
        self,
        names: set[str],
        expr,
        *,
        container_names: set[str] | None = None,
    ) -> bool:
        return (
            isinstance(expr, HirAttr)
            and self._expr_is_exception_record_view_expr(expr.obj, names, container_names)
            and expr.name == "payload"
        )

    def _expr_is_none_literal(self, expr) -> bool:
        return isinstance(expr, HirLiteral) and expr.value is None

    def _expr_is_except_binding_type_id_view(self, names: set[str], expr) -> bool:
        if isinstance(expr, HirTypeExpr):
            return isinstance(expr.expr, HirNameRef) and expr.expr.name in names
        if isinstance(expr, HirIsinstance):
            return isinstance(expr.expr, HirNameRef) and expr.expr.name in names
        return False
