"""Call inference 的 destructor_boundary 职责分片 3。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.call_expressions import (
    BUILTIN_EXCEPTIONS,
    HirCall,
    HirClass,
    HirFunction,
    HirNameRef,
)

class _CallExpressionInferenceDestructorBoundary03:
    """封装 destructor_boundary 相关的 HIR 调用语义。"""

    def _destructor_raise_expr_uses_restricted_exception_boundary(
        self,
        expr,
        visiting: set[int],
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> bool:
        if expr is None:
            return False
        local_receivers = local_receivers or set()
        self_ref_receivers = self_ref_receivers or set()
        if (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name in BUILTIN_EXCEPTIONS
        ):
            return any(
                self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                for arg in expr.args
            ) or any(
                self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                for arg in expr.kwargs.values()
            ) or bool(expr.kw_unpack_args)
        if (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and isinstance(getattr(expr.callee, "resolved_def", None), HirClass)
            and self._is_exception_class(expr.callee.resolved_def)
        ):
            if any(
                self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                for arg in expr.args
            ):
                return True
            if any(
                self._destructor_expr_uses_restricted_exception_boundary(arg, visiting, local_receivers, self_ref_receivers)
                for arg in expr.kwargs.values()
            ):
                return True
            if expr.kw_unpack_args:
                return True
            return self._destructor_user_exception_constructor_uses_restricted_boundary(
                getattr(expr, "resolved_ctor", None),
                visiting,
            )
        return self._destructor_expr_uses_restricted_exception_boundary(
            expr,
            visiting,
            local_receivers,
            self_ref_receivers,
        )

    def _destructor_user_exception_constructor_uses_restricted_boundary(
        self,
        ctor: HirFunction | None,
        visiting: set[int],
    ) -> bool:
        if ctor is None:
            return False
        ctor_id = id(ctor)
        if ctor_id in visiting:
            return True
        body = getattr(ctor, "body", None)
        if body is None:
            return True
        visiting.add(ctor_id)
        try:
            return self._destructor_body_uses_restricted_exception_boundary(body, visiting)
        finally:
            visiting.remove(ctor_id)
