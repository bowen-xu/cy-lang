"""MIR lowering for list/dict and constructor-like expressions."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, cast, override

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirExpression,
    HirListLiteral,
    HirNewExpr,
    HirRefExpr,
    HirSetLiteral,
    HirTupleLiteral,
    HirType,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVrefExpr,
)
from cyc.mir.constructor_expression_host import ConstructorExpressionHost
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirVar
from cyc.mir.std_container_literals import (
    lower_std_container_literal_expr,
    std_container_class_for_literal,
)

if TYPE_CHECKING:
    _ConstructorExpressionHostBase = ConstructorExpressionHost
else:
    class _ConstructorExpressionHostBase:
        pass

__all__: list[str] = ["ConstructorContainerLiteralMixin"]


class ConstructorContainerLiteralMixin(_ConstructorExpressionHostBase, ABC):
    """Dispatch constructor-like expressions and lower list/dict literals."""

    def _lower_constructor_expr(
        self: ConstructorExpressionHost,
        expr: HirExpression,
    ) -> tuple[MirVar, HirType | None] | None:
        """Dispatch a constructor-like HIR node to its corresponding lowering path."""

        if isinstance(expr, HirTupleLiteral):
            return self._lower_tuple_literal(expr)
        if isinstance(expr, HirListLiteral):
            return self._lower_list_literal(expr)
        if isinstance(expr, HirDictLiteral):
            return self._lower_dict_literal(expr)
        if isinstance(expr, HirSetLiteral):
            return self._lower_set_literal(expr)
        if isinstance(expr, HirArrayConsExpr):
            return self._lower_array_constructor(expr)
        if isinstance(expr, HirVariantConsExpr):
            return self._lower_variant_constructor(expr)
        if isinstance(expr, HirRefExpr):
            return self._lower_ref_constructor(expr)
        if isinstance(expr, HirCrefExpr):
            return self._lower_cref_constructor(expr)
        if isinstance(expr, HirCrefLoadExpr):
            return self._lower_cref_load(expr)
        if isinstance(expr, HirVrefExpr):
            return self._lower_vref_constructor(expr)
        if isinstance(expr, HirUnsafeCastExpr):
            return self._lower_unsafe_cast(expr)
        if isinstance(expr, HirNewExpr):
            return self._lower_new_expr(expr)
        return None

    @override
    def _lower_list_literal(
        self: ConstructorExpressionHost,
        expr: HirListLiteral,
    ) -> tuple[MirVar, HirType | None]:
        """Lower a list literal via the monomorphized ``std.list`` class."""

        list_type = self._canonical_type(expr.resolved_type)
        full_host = cast(FunctionLoweringHost, cast(object, self))
        std_list_cls = std_container_class_for_literal(
            full_host._classes, list_type, expr
        )
        if std_list_cls is None:
            raise TypeError(
                f"List literal requires a monomorphized std.list class, got {list_type}"
            )
        return lower_std_container_literal_expr(full_host, expr, std_list_cls)

    @override
    def _lower_dict_literal(
        self: ConstructorExpressionHost,
        expr: HirDictLiteral,
    ) -> tuple[MirVar, HirType | None]:
        """Lower a dict literal via the monomorphized ``std.dict`` class."""

        dict_type = self._canonical_type(expr.resolved_type)
        full_host = cast(FunctionLoweringHost, cast(object, self))
        std_dict_cls = std_container_class_for_literal(
            full_host._classes, dict_type, expr
        )
        if std_dict_cls is None:
            raise TypeError(
                f"Dict literal requires a monomorphized std.dict class, got {dict_type}"
            )
        return lower_std_container_literal_expr(full_host, expr, std_dict_cls)
