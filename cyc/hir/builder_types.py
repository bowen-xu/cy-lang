"""Type-expression parsing helpers for the HIR builder."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.nodes import (
    HirArrayType,
    HirAssociatedTypeRef,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirFuncType,
    HirGenericClassType,
    HirNode,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.source_location import attach_span_from_context

if TYPE_CHECKING:
    from cyc.hir.builder_visitor_host import BuilderVisitorHost

    _TypeBuilderHostBase = BuilderVisitorHost
else:

    class _TypeBuilderHostBase:
        pass


class _TextToken(Protocol):
    def getText(self) -> str:
        """Return the source text of a token."""

        ...

__all__: list[str] = ["TypeBuilderMixin"]


PRIMITIVE_TYPES = {
    "int8": PrimitiveKind.INT8,
    "int16": PrimitiveKind.INT16,
    "int32": PrimitiveKind.INT32,
    "int64": PrimitiveKind.INT64,
    "uint8": PrimitiveKind.UINT8,
    "uint16": PrimitiveKind.UINT16,
    "uint32": PrimitiveKind.UINT32,
    "uint64": PrimitiveKind.UINT64,
    "float32": PrimitiveKind.FLOAT32,
    "float64": PrimitiveKind.FLOAT64,
    "bool": PrimitiveKind.BOOL,
    "None": PrimitiveKind.NONETYPE,
    "NoneType": PrimitiveKind.NONETYPE,
}


class TypeBuilderMixin(_TypeBuilderHostBase):
    """Build HIR type nodes from ANTLR type-expression contexts."""

    @override
    def build_type(self, ctx: object) -> HirType:
        """Expose type construction to match-pattern and expression-stack collaborators."""

        return self._visit_type(
            cast(
                CyParser.Type_exprContext
                | CyParser.Type_alias_type_exprContext
                | CyParser.Type_termContext
                | CyParser.Type_alias_type_termContext
                | None,
                ctx,
            )
        )

    @override
    def build_param_type(
        self,
        ctx: CyParser.Type_exprContext | None,
    ) -> tuple[HirType, bool]:
        """Expose callable parameter type construction to expression-stack collaborators."""

        return self._visit_param_type(ctx)

    @staticmethod
    def _type_expr_at(
        type_exprs: Sequence[CyParser.Type_exprContext], index: int
    ) -> CyParser.Type_exprContext:
        if index >= len(type_exprs):
            raise ValueError("type expression is missing a required argument")
        return type_exprs[index]

    @override
    def _visit_param_type(
        self,
        ctx: CyParser.Type_exprContext | None,
    ) -> tuple[HirType, bool]:
        """Visit a callable parameter type, lowering top-level ``ilist[T]`` to a flag."""
        if ctx is None:
            return HirUnresolvedType(name="?"), False
        ilist_inner_ctx = self._extract_top_level_ilist_inner(ctx)
        if ilist_inner_ctx is not None:
            inner = self._visit_type(ilist_inner_ctx)
            return (
                attach_span_from_context(
                    HirGenericClassType(name="list", type_args=[inner]),
                    ctx,
                ),
                True,
            )
        return self._visit_type(ctx), False

    def _extract_top_level_ilist_inner(
        self,
        ctx: CyParser.Type_exprContext,
    ) -> CyParser.Type_exprContext | None:
        """Return the inner type expression if ``ctx`` is a top-level ``ilist[T]``."""
        current: CyParser.Type_exprContext = ctx
        while True:
            terms = cast(
                CyParser.Type_termContext | list[CyParser.Type_termContext] | None,
                current.type_term(),
            )
            if isinstance(terms, list):
                if len(terms) != 1:
                    return None
                term = terms[0]
            elif terms is not None:
                term = terms
            else:
                return None
            text = term.getText()
            type_exprs = cast(
                CyParser.Type_exprContext | list[CyParser.Type_exprContext] | None,
                term.type_expr(),
            )
            if type_exprs is None:
                expr_list: list[CyParser.Type_exprContext] = []
            elif isinstance(type_exprs, list):
                expr_list = type_exprs
            else:
                expr_list = [type_exprs]
            if text.startswith("(") and text.endswith(")") and len(expr_list) == 1:
                current = expr_list[0]
                continue
            if text.startswith("ilist["):
                return self._type_expr_at(expr_list, 0)
            return None

    @override
    def _visit_type(
        self,
        ctx: CyParser.Type_exprContext
        | CyParser.Type_alias_type_exprContext
        | CyParser.Type_termContext
        | CyParser.Type_alias_type_termContext
        | None,
    ) -> HirType:
        """Visit a type_expr or type_term context and return HirType."""
        if ctx is None:
            return HirUnresolvedType(name="?")
        return attach_span_from_context(self._visit_type_inner(ctx), ctx)

    def _visit_type_inner(
        self,
        ctx: CyParser.Type_exprContext
        | CyParser.Type_alias_type_exprContext
        | CyParser.Type_termContext
        | CyParser.Type_alias_type_termContext,
    ) -> HirType:
        if isinstance(ctx, CyParser.Type_alias_type_exprContext):
            terms = cast(
                CyParser.Type_alias_type_termContext
                | list[CyParser.Type_alias_type_termContext]
                | None,
                ctx.type_alias_type_term(),
            )
            if isinstance(terms, list):
                first = self._visit_type_term(terms[0])
            else:
                first = self._visit_type_term(terms)
            extra_terms = cast(
                CyParser.Type_termContext | list[CyParser.Type_termContext] | None,
                ctx.type_term(),
            )
            if extra_terms and not isinstance(extra_terms, list):
                extra_terms = [extra_terms]
            if extra_terms:
                return HirUnionType(
                    members=[first]
                    + [self._visit_type_term(term) for term in extra_terms]
                )
            return first

        if isinstance(ctx, CyParser.Type_exprContext):
            terms = cast(
                CyParser.Type_termContext | list[CyParser.Type_termContext] | None,
                ctx.type_term(),
            )
            if isinstance(terms, list) and len(terms) > 1:
                return HirUnionType(
                    members=[self._visit_type_term(term) for term in terms]
                )
            if isinstance(terms, list):
                if not terms:
                    return HirUnresolvedType(name="?")
                return self._visit_type_term(terms[0])
            return self._visit_type_term(terms)

        return self._visit_type_term(ctx)

    def _visit_type_term(
        self,
        ctx: CyParser.Type_termContext | CyParser.Type_alias_type_termContext | None,
    ) -> HirType:
        """Visit a single type_term context."""
        if ctx is None:
            return HirUnresolvedType(name="?")
        return attach_span_from_context(self._visit_type_term_inner(ctx), ctx)

    def _visit_type_term_inner(
        self,
        ctx: CyParser.Type_termContext | CyParser.Type_alias_type_termContext,
    ) -> HirType:
        text = ctx.getText()
        type_exprs = cast(
            CyParser.Type_exprContext | list[CyParser.Type_exprContext] | None,
            ctx.type_expr(),
        )
        if type_exprs is None:
            type_exprs = []
        elif not isinstance(type_exprs, list):
            type_exprs = [type_exprs]

        if text.startswith("(") and text.endswith(")") and len(type_exprs) == 1:
            return self._visit_type(self._type_expr_at(type_exprs, 0))
        if text.startswith("ref["):
            return HirRefType(inner=self._visit_type(self._type_expr_at(type_exprs, 0)))
        if text.startswith("cref["):
            return HirCrefType(inner=self._visit_type(self._type_expr_at(type_exprs, 0)))
        if text == "uref":
            return HirUrefType()
        if text.startswith("vref["):
            return HirVrefType(inner=self._visit_type(self._type_expr_at(type_exprs, 0)))
        if text.startswith("ilist["):
            raise ValueError("ilist[T] is only valid as a callable parameter type")
        if text.startswith("tuple["):
            return HirTupleType(elements=[self._visit_type(t) for t in type_exprs])
        if text.startswith("array["):
            return self._visit_array_type_term(ctx, type_exprs)
        if text.startswith("variant["):
            return HirVariantType(members=[self._visit_type(t) for t in type_exprs])
        if text.startswith("const["):
            return HirConstType(inner=self._visit_type(self._type_expr_at(type_exprs, 0)))
        if text.startswith("type["):
            return HirTypeObjectType(inner=self._visit_type(self._type_expr_at(type_exprs, 0)))
        if text.startswith("optional["):
            members = [self._visit_type(t) for t in type_exprs]
            members.append(HirPrimitiveType(kind=PrimitiveKind.NONETYPE))
            return HirVariantType(members=members)
        if text.startswith("callable["):
            return HirFuncType(
                params=[self._visit_type(t) for t in type_exprs[:-1]],
                return_type=self._visit_type(type_exprs[-1])
                if type_exprs
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE),
            )

        if isinstance(ctx, CyParser.Type_termContext):
            primary = ctx.type_primary()
            if primary is not None:
                return self._visit_type_primary(primary)
        if isinstance(ctx, CyParser.Type_alias_type_termContext):
            primary = ctx.type_alias_type_primary()
            if primary is not None:
                return self._visit_type_primary(primary)

        return self._visit_type_name(text)

    def _visit_array_type_term(
        self,
        ctx: CyParser.Type_termContext | CyParser.Type_alias_type_termContext,
        type_exprs: Sequence[CyParser.Type_exprContext],
    ) -> HirArrayType:
        size = "..."
        exprs = cast(
            CyParser.ExprContext | list[CyParser.ExprContext] | None,
            ctx.expr(),
        )
        if exprs and not isinstance(exprs, list):
            exprs = [exprs]
        if exprs:
            size = cast(HirNode, self.eval_expression(exprs[0], "array size"))
        return HirArrayType(inner=self._visit_type(type_exprs[0]), size=size)

    def _visit_type_name(self, name: str) -> HirType:
        if name == "ptr":
            raise ValueError("ptr[T] expects exactly one type argument")
        primitive = PRIMITIVE_TYPES.get(name)
        if primitive is not None:
            return HirPrimitiveType(kind=primitive)
        if "." in name:
            owner, associated = name.rsplit(".", 1)
            return HirAssociatedTypeRef(protocol_name=owner, name=associated)
        return HirUnresolvedType(name=name)

    def _visit_type_primary(
        self,
        ctx: CyParser.Type_primaryContext | CyParser.Type_alias_type_primaryContext,
    ) -> HirType:
        return attach_span_from_context(self._visit_type_primary_inner(ctx), ctx)

    def _visit_type_primary_inner(
        self,
        ctx: CyParser.Type_primaryContext | CyParser.Type_alias_type_primaryContext,
    ) -> HirType:
        text = ctx.getText()
        constraints = cast(
            CyParser.Associated_type_constraintContext
            | list[CyParser.Associated_type_constraintContext]
            | None,
            ctx.associated_type_constraint(),
        )
        if constraints and not isinstance(constraints, list):
            constraints = [constraints]
        if constraints:
            name = text.split("[", 1)[0]
            associated_types: dict[str, HirType] = {}
            for item in constraints:
                token = item.NAME()
                if token is not None:
                    associated_types[
                        cast(_TextToken, cast(object, token)).getText()
                    ] = self._visit_type(item.type_expr())
            return HirConstrainedProtocolType(
                name=name,
                associated_types=associated_types,
            )
        type_args = cast(
            CyParser.Type_exprContext | list[CyParser.Type_exprContext] | None,
            ctx.type_expr(),
        )
        if type_args and not isinstance(type_args, list):
            type_args = [type_args]
        if type_args:
            name = text.split("[", 1)[0]
            if name == "ptr":
                if len(type_args) != 1:
                    raise ValueError("ptr[T] expects exactly one type argument")
                return HirPtrType(inner=self._visit_type(type_args[0]))
            return HirGenericClassType(
                name=name,
                type_args=[self._visit_type(type_arg) for type_arg in type_args],
            )
        return self._visit_type_name(text)
