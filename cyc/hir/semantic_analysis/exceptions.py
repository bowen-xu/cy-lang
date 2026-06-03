"""Exception statement inference helpers."""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import HirCall, HirClass, HirNameRef, HirPrimitiveType, HirRaise, PrimitiveKind


class ExceptionInferenceMixin:
    """Validate currently supported built-in exception raise forms."""

    def _infer_raise_stmt(self, stmt: HirRaise) -> None:
        if stmt.expr is None:
            if not getattr(self, "_catch_depth", 0):
                raise self._type_error_cls("bare raise is only valid inside catch")
            return
        self._infer_expr(stmt.expr)
        if isinstance(stmt.expr, HirNameRef) and stmt.expr.name in BUILTIN_EXCEPTIONS:
            return
        if self._is_builtin_exception_constructor(stmt.expr):
            self._check_builtin_exception_constructor(stmt.expr)
            return
        if self._is_user_exception_constructor(stmt.expr):
            return
        raise self._type_error_cls("raise currently supports built-in exceptions or class exception constructor calls")

    def _is_builtin_exception_constructor(self, expr) -> bool:
        return (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name in BUILTIN_EXCEPTIONS
        )

    def _is_user_exception_constructor(self, expr) -> bool:
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and isinstance(getattr(expr.callee, "resolved_def", None), HirClass)
        ):
            return False
        return getattr(expr, "resolved_ctor", None) is not None or (not expr.args and not expr.kwargs)

    def _check_builtin_exception_constructor(self, expr: HirCall) -> None:
        if expr.kwargs:
            raise self._type_error_cls("built-in exception messages must be positional")
        if len(expr.args) > 1:
            raise self._type_error_cls("built-in exception constructor accepts at most one message")
        if expr.args:
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.STR),
                expr.args[0].resolved_type,
            )
