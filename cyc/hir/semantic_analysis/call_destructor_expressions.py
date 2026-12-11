"""Restricted exception boundary scan for destructor expressions."""

from __future__ import annotations

from typing import override

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirGenericClassConsExpr,
    HirHasattr,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirLiteral,
    HirNameRef,
    HirNewExpr,
    HirRefExpr,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirTypeExpr,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
)
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)

__all__: list[str] = ["CallDestructorExpressionMixin"]


class CallDestructorExpressionMixin(CallExpressionInferenceMixinBase):
    """Recursively scan destructor expressions for restricted exception boundaries."""

    @override
    def _destructor_expr_uses_restricted_exception_boundary(
        self,
        expr: HirExpression | None,
        visiting: set[int],
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> bool:
        if expr is None or isinstance(expr, (HirLiteral, HirNameRef)):
            return False
        local_receivers = local_receivers or set()
        self_ref_receivers = self_ref_receivers or set()
        for scanner in (
            self._destructor_call_expr_uses_restricted_boundary,
            self._destructor_operator_expr_uses_restricted_boundary,
            self._destructor_collection_expr_uses_restricted_boundary,
            self._destructor_wrapped_expr_uses_restricted_boundary,
        ):
            result = scanner(
                expr,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
            if result is not None:
                return result
        return True

    def _destructor_call_expr_uses_restricted_boundary(
        self,
        expr: HirExpression,
        visiting: set[int],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> bool | None:
        if not isinstance(expr, HirCall):
            return None
        if self._destructor_call_arguments_use_restricted_boundary(
            expr, visiting, local_receivers, self_ref_receivers
        ):
            return True
        return self._destructor_call_target_uses_restricted_boundary(
            expr, visiting, local_receivers, self_ref_receivers
        )

    def _destructor_call_arguments_use_restricted_boundary(
        self,
        expr: HirCall,
        visiting: set[int],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> bool:
        arguments = (*expr.args, *expr.kwargs.values(), *expr.kw_unpack_args)
        return any(
            self._destructor_expr_uses_restricted_exception_boundary(
                arg, visiting, local_receivers, self_ref_receivers
            )
            for arg in arguments
        )

    def _destructor_call_target_uses_restricted_boundary(
        self,
        expr: HirCall,
        visiting: set[int],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> bool:
        ctor = expr.resolved_ctor
        if ctor is not None:
            if not isinstance(ctor, HirFunction):
                raise TypeError("resolved constructor must be a function")
            target_class = self._destructor_constructor_expr_class(expr)
            if (
                target_class is None
                or not self._destructor_constructor_call_is_static_no_unwind(
                    target_class,
                    ctor,
                    require_current_destructor=False,
                )
            ):
                return True
            return self._destructor_call_arguments_use_restricted_boundary(
                expr, visiting, local_receivers, self_ref_receivers
            )
        target_class = self._destructor_constructor_expr_class(expr)
        if target_class is not None:
            return bool(
                expr.args or expr.kwargs or expr.kw_unpack_args
            ) or self._destructor_class_has_cleanup_risk(target_class, set())
        if (
            expr.type_object_constructor_class is not None
            or expr.runtime_dispatch.interface_type_object_constructor_cases
            or expr.runtime_dispatch.variant_type_object_constructor_cases
        ):
            return True
        staticmethod_target = self._destructor_staticmethod_call_target(expr)
        if staticmethod_target is not None:
            return not self._destructor_exception_propagating_target_is_supported(
                staticmethod_target,
                visiting,
            )
        method_target = self._destructor_instance_method_call_target(
            expr, local_receivers, self_ref_receivers
        )
        if method_target is not None:
            (
                target,
                allow_self_method,
                allow_self_field_method,
                allow_local_constructor_method,
            ) = method_target
            return not self._destructor_exception_propagating_target_is_supported(
                target,
                visiting,
                allow_self_method=allow_self_method,
                allow_self_field_method=allow_self_field_method,
                allow_local_constructor_method=allow_local_constructor_method,
            )
        if not isinstance(expr.callee, HirNameRef):
            return True
        target = expr.resolved_func
        if target is None and isinstance(expr.callee.resolved_def, HirFunction):
            target = expr.callee.resolved_def
        if not isinstance(target, HirFunction):
            return True
        return not self._destructor_exception_propagating_target_is_supported(
            target, visiting
        )

    def _destructor_operator_expr_uses_restricted_boundary(
        self,
        expr: HirExpression,
        visiting: set[int],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> bool | None:
        if isinstance(expr, (HirNewExpr, HirGenericClassConsExpr, HirArrayConsExpr)):
            return True
        if isinstance(expr, HirBinOp):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.left,
                visiting,
                local_receivers,
                self_ref_receivers,
            ) or self._destructor_expr_uses_restricted_exception_boundary(
                expr.right,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(expr, HirUnaryOp):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.operand,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(expr, HirTernary):
            return (
                self._destructor_expr_uses_restricted_exception_boundary(
                    expr.cond,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                )
                or self._destructor_expr_uses_restricted_exception_boundary(
                    expr.true_val,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                )
                or self._destructor_expr_uses_restricted_exception_boundary(
                    expr.false_val,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                )
            )
        if isinstance(expr, HirSubscript):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.obj,
                visiting,
                local_receivers,
                self_ref_receivers,
            ) or self._destructor_expr_uses_restricted_exception_boundary(
                expr.index,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(expr, HirAttr):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.obj,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(expr, HirSlice):
            return any(
                part is not None
                and self._destructor_expr_uses_restricted_exception_boundary(
                    part,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                )
                for part in (expr.start, expr.stop, expr.step)
            )
        return None

    def _destructor_collection_expr_uses_restricted_boundary(
        self,
        expr: HirExpression,
        visiting: set[int],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> bool | None:
        if isinstance(expr, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            return any(
                self._destructor_expr_uses_restricted_exception_boundary(
                    element,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                )
                for element in expr.elements
            )
        if isinstance(expr, HirDictLiteral):
            return any(
                self._destructor_expr_uses_restricted_exception_boundary(
                    key,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                )
                or self._destructor_expr_uses_restricted_exception_boundary(
                    value,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                )
                for key, value in expr.entries
            )
        return None

    def _destructor_wrapped_expr_uses_restricted_boundary(
        self,
        expr: HirExpression,
        visiting: set[int],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> bool | None:
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.target,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(expr, HirCrefLoadExpr):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.source,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(expr, HirUnsafeCastExpr):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.value,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(expr, (HirIsinstance, HirTypeExpr)):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.expr,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(expr, HirHasattr):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.obj,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(expr, HirVariantConsExpr):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.value,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(expr, HirStarArg):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.value,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(expr, HirKwStarArg):
            return self._destructor_expr_uses_restricted_exception_boundary(
                expr.value,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        return None
