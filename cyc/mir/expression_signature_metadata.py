"""Callable signature metadata inference for expression helpers."""

from __future__ import annotations

__all__: list[str] = ["ExpressionSignatureMetadataMixin"]

from cyc.hir.nodes import (
    HirExpression,
    HirNameRef,
    HirParam,
    HirRefType,
    HirSubscript,
    HirType,
    HirVarDecl,
)
from cyc.mir.expression_helper_host import ExpressionHelperHost


class ExpressionSignatureMetadataMixin:
    """Encapsulate MIR helpers related to signature_metadata."""

    def _expr_storage_type_hint(
        self: ExpressionHelperHost, expr: HirExpression
    ) -> HirType | None:
        typ = expr.resolved_type
        if typ is not None:
            return typ
        if isinstance(expr, HirNameRef):
            resolved = expr.resolved_def
            if isinstance(resolved, HirExpression):
                typ = resolved.resolved_type
            elif isinstance(resolved, (HirVarDecl, HirParam)):
                typ = resolved.type_annotation
            if typ is not None:
                return typ
        if isinstance(expr, HirSubscript):
            obj_type = self._canonical_type(self._expr_storage_type_hint(expr.obj))
            if isinstance(obj_type, HirRefType):
                return obj_type.inner
        return None
