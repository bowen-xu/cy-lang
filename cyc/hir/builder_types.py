"""Type-expression parsing helpers for the HIR builder."""

from __future__ import annotations

from collections.abc import Sequence

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.nodes import (
    HirArrayType,
    HirAssociatedTypeRef,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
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
    "str": PrimitiveKind.STR,
    "None": PrimitiveKind.NONETYPE,
    "NoneType": PrimitiveKind.NONETYPE,
}


class TypeBuilderMixin:
    """Build HIR type nodes from ANTLR type-expression contexts."""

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

        if isinstance(ctx, CyParser.Type_alias_type_exprContext):
            terms = ctx.type_alias_type_term()
            if isinstance(terms, list):
                first = self._visit_type_term(terms[0])
            else:
                first = self._visit_type_term(terms)
            extra_terms = ctx.type_term()
            if extra_terms and not isinstance(extra_terms, list):
                extra_terms = [extra_terms]
            if extra_terms:
                return HirUnionType(
                    members=[first]
                    + [self._visit_type_term(term) for term in extra_terms]
                )
            return first

        if isinstance(ctx, CyParser.Type_exprContext):
            terms = ctx.type_term()
            if isinstance(terms, list) and len(terms) > 1:
                return HirUnionType(
                    members=[self._visit_type_term(term) for term in terms]
                )
            if isinstance(terms, list):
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

        text = ctx.getText()
        type_exprs = ctx.type_expr()
        if type_exprs and not isinstance(type_exprs, list):
            type_exprs = [type_exprs]

        if text.startswith("(") and text.endswith(")") and len(type_exprs) == 1:
            return self._visit_type(type_exprs[0])
        if text.startswith("ref["):
            return HirRefType(inner=self._visit_type(type_exprs[0]))
        if text.startswith("cref["):
            return HirCrefType(inner=self._visit_type(type_exprs[0]))
        if text == "uref":
            return HirUrefType()
        if text.startswith("vref["):
            return HirVrefType(inner=self._visit_type(type_exprs[0]))
        if text.startswith("list["):
            return HirListType(inner=self._visit_type(type_exprs[0]))
        if text.startswith("ilist["):
            return HirIListType(inner=self._visit_type(type_exprs[0]))
        if text.startswith("dict["):
            return HirDictType(
                key=self._visit_type(type_exprs[0]),
                value=self._visit_type(type_exprs[1]),
            )
        if text.startswith("set["):
            return HirSetType(inner=self._visit_type(type_exprs[0]))
        if text.startswith("tuple["):
            return HirTupleType(elements=[self._visit_type(t) for t in type_exprs])
        if text.startswith("array["):
            return self._visit_array_type_term(ctx, type_exprs)
        if text.startswith("variant["):
            return HirVariantType(members=[self._visit_type(t) for t in type_exprs])
        if text.startswith("const["):
            return HirConstType(inner=self._visit_type(type_exprs[0]))
        if text.startswith("type["):
            return HirTypeObjectType(inner=self._visit_type(type_exprs[0]))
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

        if isinstance(ctx, CyParser.Type_termContext) and ctx.type_primary():
            return self._visit_type_primary(ctx.type_primary())
        if (
            isinstance(ctx, CyParser.Type_alias_type_termContext)
            and ctx.type_alias_type_primary()
        ):
            return self._visit_type_primary(ctx.type_alias_type_primary())

        return self._visit_type_name(text)

    def _visit_array_type_term(
        self,
        ctx: CyParser.Type_termContext | CyParser.Type_alias_type_termContext,
        type_exprs: Sequence[CyParser.Type_exprContext],
    ) -> HirArrayType:
        size = "..."
        exprs = ctx.expr()
        if exprs and not isinstance(exprs, list):
            exprs = [exprs]
        if exprs:
            size = self.visit(exprs[0])
        return HirArrayType(inner=self._visit_type(type_exprs[0]), size=size)

    def _visit_type_name(self, name: str) -> HirType:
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
        text = ctx.getText()
        constraints = ctx.associated_type_constraint()
        if constraints and not isinstance(constraints, list):
            constraints = [constraints]
        if constraints:
            name = text.split("[", 1)[0]
            return HirConstrainedProtocolType(
                name=name,
                associated_types={
                    item.NAME().getText(): self._visit_type(item.type_expr())
                    for item in constraints
                },
            )
        type_args = ctx.type_expr()
        if type_args and not isinstance(type_args, list):
            type_args = [type_args]
        if type_args:
            name = text.split("[", 1)[0]
            return HirGenericClassType(
                name=name,
                type_args=[self._visit_type(type_arg) for type_arg in type_args],
            )
        return self._visit_type_name(text)
