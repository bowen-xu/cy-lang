"""Call inference 的 destructor_boundary 职责分片 6。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.call_expressions import (
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirFunction,
    HirHasattr,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirLiteral,
    HirNameRef,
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

class _CallExpressionInferenceDestructorBoundary06:
    """封装 destructor_boundary 相关的 HIR 调用语义。"""

    def _destructor_expr_may_unwind(self, expr, visiting: set[int]) -> bool:
        if expr is None or isinstance(expr, (HirLiteral, HirNameRef)):
            return False
        if isinstance(expr, HirCall):
            ctor = getattr(expr, "resolved_ctor", None)
            if ctor is not None:
                target_class = self._destructor_constructor_expr_class(expr)
                if target_class is None or not self._destructor_constructor_call_is_static_no_unwind(
                    target_class,
                    ctor,
                    require_current_destructor=False,
                ):
                    return True
                return any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.args) or any(
                    self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kwargs.values()
                ) or any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kw_unpack_args)
            target_class = self._destructor_constructor_expr_class(expr)
            if target_class is not None:
                return bool(expr.args or expr.kwargs or expr.kw_unpack_args) or self._destructor_class_has_cleanup_risk(
                    target_class,
                    set(),
                )
            staticmethod_target = self._destructor_staticmethod_call_target(expr)
            if staticmethod_target is not None:
                if not self._destructor_target_is_static_no_unwind(staticmethod_target, visiting):
                    return True
                return any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.args) or any(
                    self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kwargs.values()
            ) or any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kw_unpack_args)
            method_target = self._destructor_instance_method_call_target(expr)
            if method_target is not None:
                target = method_target[0]
                if not self._destructor_target_is_static_no_unwind(target, visiting):
                    return True
                return any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.args) or any(
                    self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kwargs.values()
                ) or any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kw_unpack_args)
            if not isinstance(expr.callee, HirNameRef):
                return True
            target = getattr(expr, "resolved_func", None)
            if target is None and isinstance(getattr(expr.callee, "resolved_def", None), HirFunction):
                target = expr.callee.resolved_def
            if not isinstance(target, HirFunction) or not self._destructor_target_is_static_no_unwind(target, visiting):
                return True
            return any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.args) or any(
                self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kwargs.values()
            ) or any(self._destructor_expr_may_unwind(arg, visiting) for arg in expr.kw_unpack_args)
        if isinstance(expr, HirBinOp):
            return self._destructor_expr_may_unwind(expr.left, visiting) or self._destructor_expr_may_unwind(expr.right, visiting)
        if isinstance(expr, HirUnaryOp):
            return self._destructor_expr_may_unwind(expr.operand, visiting)
        if isinstance(expr, HirTernary):
            return (
                self._destructor_expr_may_unwind(expr.cond, visiting)
                or self._destructor_expr_may_unwind(expr.true_val, visiting)
                or self._destructor_expr_may_unwind(expr.false_val, visiting)
            )
        if isinstance(expr, HirSubscript):
            return self._destructor_expr_may_unwind(expr.obj, visiting) or self._destructor_expr_may_unwind(expr.index, visiting)
        if isinstance(expr, HirAttr):
            return self._destructor_expr_may_unwind(expr.obj, visiting)
        if isinstance(expr, HirSlice):
            return any(
                part is not None and self._destructor_expr_may_unwind(part, visiting)
                for part in (expr.start, expr.stop, expr.step)
            )
        if isinstance(expr, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            return any(self._destructor_expr_may_unwind(element, visiting) for element in expr.elements)
        if isinstance(expr, HirDictLiteral):
            return any(
                self._destructor_expr_may_unwind(key, visiting) or self._destructor_expr_may_unwind(value, visiting)
                for key, value in expr.entries
            )
        if isinstance(expr, (HirRefExpr, HirCrefExpr, HirCrefLoadExpr)):
            return self._destructor_expr_may_unwind(getattr(expr, "target", None) or getattr(expr, "source", None), visiting)
        if isinstance(expr, HirUnsafeCastExpr):
            return self._destructor_expr_may_unwind(expr.value, visiting)
        if isinstance(expr, (HirIsinstance, HirTypeExpr)):
            return self._destructor_expr_may_unwind(expr.expr, visiting)
        if isinstance(expr, HirHasattr):
            return self._destructor_expr_may_unwind(expr.obj, visiting)
        if isinstance(expr, HirVariantConsExpr):
            return self._destructor_expr_may_unwind(expr.value, visiting)
        if isinstance(expr, HirStarArg):
            return self._destructor_expr_may_unwind(expr.value, visiting)
        if isinstance(expr, HirKwStarArg):
            return self._destructor_expr_may_unwind(expr.value, visiting)
        return True
