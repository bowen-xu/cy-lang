"""Expression and type traversal for name resolution."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAssociatedTypeRef,
    HirAttr,
    HirBinOp,
    HirCall,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirGenericClassConsExpr,
    HirGenericClassType,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIListType,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirListType,
    HirLiteral,
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirPtrType,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirSetType,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeExpr,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefExpr,
    HirVrefType,
)
from cyc.hir.scope_contract import SemanticScopeView

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.name_resolution_expression_host import (
        ExpressionNameResolutionHost,
    )

    _ExpressionNameResolutionHostBase = ExpressionNameResolutionHost
else:

    class _ExpressionNameResolutionHostBase:
        pass

__all__: list[str] = ["ExpressionNameResolutionMixin"]


class ExpressionNameResolutionMixin(_ExpressionNameResolutionHostBase):
    """Resolve names that appear inside HIR expressions and type expressions."""

    def _resolve_assignment_target(self, target: HirExpression) -> None:
        target.scope = cast(
            "SemanticScopeView[HirNode, HirNode]", cast(object, self._current_scope)
        )
        if isinstance(target, HirNameRef):
            resolved = self._current_scope.lookup_in_function_scope(target.name)
            if resolved is None:
                self._check_implicit_local_write_after_outer_read(target.name)
                resolved = HirVarDecl(name=target.name)
                resolved.is_implicit_assignment_helper = True
                self._current_scope.binding_scope().define(target.name, resolved)
            target.resolved_def = resolved
            return
        if isinstance(target, HirTupleLiteral):
            for element in target.elements:
                self._resolve_assignment_target(element)
            return
        if isinstance(target, HirAttr):
            self._resolve_expr(target.obj)
            return
        if isinstance(target, HirSubscript):
            self._resolve_expr(target.obj)
            self._resolve_expr(target.index)
            return
        if isinstance(target, HirCall):
            self._resolve_expr(target)
            return
        self._resolve_expr(target)

    def _resolve_expr(self, expr: HirExpression) -> None:
        sink = self._diagnostic_sink
        if sink is not None:
            with sink.push_span(expr.span):
                self._resolve_expr_inner(expr)
            return
        self._resolve_expr_inner(expr)

    def _resolve_expr_inner(self, expr: HirExpression) -> None:
        expr.scope = cast(
            "SemanticScopeView[HirNode, HirNode]", cast(object, self._current_scope)
        )
        if isinstance(expr, HirNameRef):
            if expr.generic_type_object_type is not None:
                expr.resolved_def = None
                return
            target = self._current_scope.lookup(expr.name)
            if target:
                expr.resolved_def = target
                self._record_outer_read_before_local_write(expr.name)
                self._resolve_lambda_alias_initializer(expr)
        elif isinstance(expr, HirBinOp):
            self._resolve_expr(expr.left)
            self._resolve_expr(expr.right)
        elif isinstance(expr, HirUnaryOp):
            self._resolve_expr(expr.operand)
        elif isinstance(expr, HirCall):
            self._resolve_expr(expr.callee)
            for arg in expr.args:
                self._resolve_expr(arg)
            for arg in expr.kwargs.values():
                self._resolve_expr(arg)
            for arg in expr.kw_unpack_args:
                self._resolve_expr(arg)
        elif isinstance(expr, (HirStarArg, HirKwStarArg)):
            self._resolve_expr(expr.value)
        elif isinstance(expr, (HirTupleLiteral, HirListLiteral, HirSetLiteral)):
            for element in expr.elements:
                self._resolve_expr(element)
        elif isinstance(expr, HirDictLiteral):
            for key, value in expr.entries:
                self._resolve_expr(key)
                self._resolve_expr(value)
        elif isinstance(expr, HirArrayConsExpr):
            self._resolve_type_exprs(expr.element_type)
            self._resolve_array_size_expr(expr.size)
            for element in expr.elements:
                self._resolve_expr(element)
        elif isinstance(expr, HirGenericClassConsExpr):
            self._resolve_generic_class_cons_expr(expr)
        elif isinstance(expr, HirGenericClassTypeObjectExpr):
            self._resolve_generic_class_type_object_expr(expr)
        elif isinstance(expr, HirLiteral):
            pass
        elif isinstance(expr, HirTernary):
            self._resolve_expr(expr.cond)
            self._resolve_expr(expr.true_val)
            self._resolve_expr(expr.false_val)
        elif isinstance(expr, HirSubscript):
            self._resolve_expr(expr.obj)
            self._resolve_expr(expr.index)
        elif isinstance(expr, HirSlice):
            if expr.start:
                self._resolve_expr(expr.start)
            if expr.stop:
                self._resolve_expr(expr.stop)
            if expr.step:
                self._resolve_expr(expr.step)
        elif isinstance(expr, HirAttr):
            self._resolve_expr(expr.obj)
        elif isinstance(expr, HirVarDecl):
            self._resolve_var_decl(expr)
        elif isinstance(expr, (HirRefExpr, HirCrefExpr)):
            self._resolve_expr(expr.target)
        elif isinstance(expr, HirCrefLoadExpr):
            self._resolve_expr(expr.source)
        elif isinstance(expr, HirVrefExpr):
            self._resolve_type_exprs(expr.target_type)
            self._resolve_expr(expr.target)
        elif isinstance(expr, HirVariantConsExpr):
            self._resolve_type_exprs(expr.variant_type)
            self._resolve_expr(expr.value)
        elif isinstance(expr, HirUnsafeCastExpr):
            self._resolve_type_exprs(expr.target_type)
            self._resolve_expr(expr.value)
        elif isinstance(expr, HirNewExpr):
            self._resolve_new_expr(expr)
        elif isinstance(expr, (HirIsinstance, HirTypeExpr)):
            self._resolve_expr(expr.expr)
        elif isinstance(expr, HirHasattr):
            self._resolve_expr(expr.obj)

    def _resolve_generic_class_cons_expr(self, expr: HirGenericClassConsExpr) -> None:
        """Resolve the name, type arguments, and arguments of a generic class constructor."""

        target = self._current_scope.lookup(expr.class_name)
        if target:
            expr.resolved_def = target
        for type_arg in expr.type_args:
            self._resolve_type_exprs(type_arg)
        for arg in expr.args:
            self._resolve_expr(arg)
        for arg in expr.kwargs.values():
            self._resolve_expr(arg)
        for arg in expr.kw_unpack_args:
            self._resolve_expr(arg)

    def _resolve_generic_class_type_object_expr(
        self, expr: HirGenericClassTypeObjectExpr
    ) -> None:
        """Resolve the name and type arguments of a generic class type-object."""

        target = self._current_scope.lookup(expr.class_name)
        if target:
            expr.resolved_def = target
        for type_arg in expr.type_args:
            self._resolve_type_exprs(type_arg)

    def _resolve_new_expr(self, expr: HirNewExpr) -> None:
        """Resolve the target type, placement, and call arguments of a new expression."""

        self._resolve_type_exprs(expr.target_type)
        if expr.placement is not None:
            self._resolve_expr(expr.placement)
        for arg in expr.args:
            self._resolve_expr(arg)
        for arg in expr.kwargs.values():
            self._resolve_expr(arg)
        for arg in expr.kw_unpack_args:
            self._resolve_expr(arg)

    def _resolve_type_exprs(self, typ: HirType | None) -> None:
        if typ is None:
            return
        typ.scope = cast(
            "SemanticScopeView[HirNode, HirNode]", cast(object, self._current_scope)
        )
        if isinstance(typ, HirUnresolvedType):
            return
        if isinstance(typ, HirGenericClassType):
            for type_arg in typ.type_args:
                self._resolve_type_exprs(type_arg)
        if isinstance(
            typ,
            (
                HirPtrType,
                HirRefType,
                HirCrefType,
                HirVrefType,
                HirConstType,
                HirTypeObjectType,
            ),
        ):
            self._resolve_type_exprs(typ.inner)
        elif isinstance(typ, HirAssociatedTypeRef):
            return
        elif isinstance(typ, HirConstrainedProtocolType):
            for associated_type in typ.associated_types.values():
                self._resolve_type_exprs(associated_type)
        elif isinstance(typ, (HirListType, HirIListType)):
            self._resolve_type_exprs(typ.inner)
        elif isinstance(typ, HirDictType):
            self._resolve_type_exprs(typ.key)
            self._resolve_type_exprs(typ.value)
        elif isinstance(typ, HirSetType):
            self._resolve_type_exprs(typ.inner)
        elif isinstance(typ, HirTupleType):
            for element_type in typ.elements:
                self._resolve_type_exprs(element_type)
        elif isinstance(typ, HirArrayType):
            self._resolve_type_exprs(typ.inner)
            self._resolve_array_size_expr(typ.size)
        elif isinstance(typ, (HirVariantType, HirUnionType)):
            for member in typ.members:
                self._resolve_type_exprs(member)

    def _resolve_array_size_expr(self, size: HirNode | int | str | None) -> None:
        if isinstance(size, HirExpression):
            self._resolve_expr(size)
