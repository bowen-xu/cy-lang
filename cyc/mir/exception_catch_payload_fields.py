"""Analyze record payload field accesses for an except binding."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirAttr,
    HirExpression,
    HirIsinstance,
    HirLiteral,
    HirNameRef,
    HirTypeExpr,
)
from cyc.hir.traversal import direct_hir_children
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost

__all__: list[str] = ["ExceptionCatchPayloadFieldAnalysisMixin"]


class ExceptionCatchPayloadFieldAnalysisMixin:
    """Identify read-only payload and type-id views of a zero-cost catch record."""

    def _expr_contains_record_payload_field(
        self: ExceptionAnalysisHost,
        expr: HirExpression,
        names: set[str],
        *,
        container_names: set[str] | None = None,
    ) -> bool:
        if self._expr_is_record_payload_attr(
            names,
            expr,
            container_names=container_names,
        ):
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
        self: ExceptionAnalysisHost,
        names: set[str],
        expr: HirExpression,
        *,
        container_names: set[str] | None = None,
    ) -> bool:
        return (
            isinstance(expr, HirAttr)
            and self._expr_is_exception_record_view_expr(
                expr.obj,
                names,
                container_names,
            )
            and expr.name == "payload"
        )

    def _expr_is_none_literal(
        self: ExceptionAnalysisHost,
        expr: HirExpression,
    ) -> bool:
        return isinstance(expr, HirLiteral) and expr.value is None

    def _expr_is_except_binding_type_id_view(
        self: ExceptionAnalysisHost,
        names: set[str],
        expr: HirExpression,
    ) -> bool:
        if isinstance(expr, HirTypeExpr):
            return isinstance(expr.expr, HirNameRef) and expr.expr.name in names
        if isinstance(expr, HirIsinstance):
            return isinstance(expr.expr, HirNameRef) and expr.expr.name in names
        return False
