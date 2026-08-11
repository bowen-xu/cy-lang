"""Call inference 的 destructor_boundary 职责分片 4。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.call_expressions import (
    HirArrayConsExpr,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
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


class _CallExpressionInferenceDestructorBoundary04:
    """封装 destructor_boundary 相关的 HIR 调用语义。"""

    def _destructor_expr_uses_restricted_exception_boundary(
        self,
        expr,
        visiting: set[int],
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> bool:
        if expr is None or isinstance(expr, (HirLiteral, HirNameRef)):
            return False
        local_receivers = local_receivers or set()
        self_ref_receivers = self_ref_receivers or set()
        if isinstance(expr, HirCall):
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
            if any(
                self._destructor_expr_uses_restricted_exception_boundary(
                    arg, visiting, local_receivers, self_ref_receivers
                )
                for arg in expr.kw_unpack_args
            ):
                return True
            ctor = getattr(expr, "resolved_ctor", None)
            if ctor is not None:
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
                    or any(
                        self._destructor_expr_uses_restricted_exception_boundary(
                            arg, visiting, local_receivers, self_ref_receivers
                        )
                        for arg in expr.kw_unpack_args
                    )
                )
            else:
                target_class = self._destructor_constructor_expr_class(expr)
                if target_class is not None:
                    return bool(
                        expr.args or expr.kwargs or expr.kw_unpack_args
                    ) or self._destructor_class_has_cleanup_risk(
                        target_class,
                        set(),
                    )
            if (
                getattr(expr, "_type_object_constructor_class", None) is not None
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
            target = getattr(expr, "resolved_func", None)
            if target is None and isinstance(
                getattr(expr.callee, "resolved_def", None), HirFunction
            ):
                target = expr.callee.resolved_def
            if not isinstance(target, HirFunction):
                return True
            return not self._destructor_exception_propagating_target_is_supported(
                target, visiting
            )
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
        if isinstance(expr, (HirRefExpr, HirCrefExpr, HirCrefLoadExpr)):
            return self._destructor_expr_uses_restricted_exception_boundary(
                getattr(expr, "target", None) or getattr(expr, "source", None),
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
        return True
