"""Exception boundary scan for destructor raise expressions."""

from __future__ import annotations

from typing import override

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirNameRef,
)
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)

__all__: list[str] = ["CallDestructorRaiseMixin"]


class CallDestructorRaiseMixin(CallExpressionInferenceMixinBase):
    """Check construction and call boundaries for destructor raise payloads."""

    @override
    def _destructor_raise_expr_uses_restricted_exception_boundary(
        self,
        expr: HirExpression | None,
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
            return (
                any(
                    self._destructor_expr_uses_restricted_exception_boundary(
                        arg, visiting, local_receivers, self_ref_receivers
                    )
                    for arg in expr.args
                )
                or any(
                    self._destructor_expr_uses_restricted_exception_boundary(
                        arg, visiting, local_receivers, self_ref_receivers
                    )
                    for arg in expr.kwargs.values()
                )
                or bool(expr.kw_unpack_args)
            )
        if (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and isinstance(expr.callee.resolved_def, HirClass)
            and self._is_exception_class(expr.callee.resolved_def)
        ):
            if any(
                self._destructor_expr_uses_restricted_exception_boundary(
                    arg, visiting, local_receivers, self_ref_receivers
                )
                for arg in expr.args
            ):
                return True
            if any(
                self._destructor_expr_uses_restricted_exception_boundary(
                    arg, visiting, local_receivers, self_ref_receivers
                )
                for arg in expr.kwargs.values()
            ):
                return True
            if expr.kw_unpack_args:
                return True
            ctor = expr.resolved_ctor
            if ctor is not None and not isinstance(ctor, HirFunction):
                raise TypeError("resolved constructor must be a function")
            return self._destructor_user_exception_constructor_uses_restricted_boundary(
                ctor, visiting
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
        body = ctor.body
        visiting.add(ctor_id)
        try:
            return self._destructor_body_uses_restricted_exception_boundary(
                body, visiting
            )
        finally:
            visiting.remove(ctor_id)
