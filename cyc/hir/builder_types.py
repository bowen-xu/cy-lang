"""Type-expression parsing helpers for the HIR builder."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUrefType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)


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

    def _visit_type(self, ctx) -> HirType:
        """Visit a type_expr or type_term context and return HirType."""
        if ctx is None:
            return HirUnresolvedType(name="?")

        if hasattr(ctx, "type_term"):
            terms = ctx.type_term()
            if isinstance(terms, list) and len(terms) > 1:
                return HirUnionType(members=[self._visit_type_term(term) for term in terms])
            if isinstance(terms, list):
                return self._visit_type_term(terms[0])
            return self._visit_type_term(terms)

        return self._visit_type_term(ctx)

    def _visit_type_term(self, ctx) -> HirType:
        """Visit a single type_term context."""
        if ctx is None:
            return HirUnresolvedType(name="?")

        text = ctx.getText()
        type_exprs = ctx.type_expr() if hasattr(ctx, "type_expr") else []
        if type_exprs and not isinstance(type_exprs, list):
            type_exprs = [type_exprs]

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
        if text.startswith("optional["):
            members = [self._visit_type(t) for t in type_exprs]
            members.append(HirPrimitiveType(kind=PrimitiveKind.NONETYPE))
            return HirVariantType(members=members)
        if text.startswith("callable["):
            return HirFuncType(
                params=[self._visit_type(t) for t in type_exprs[:-1]],
                return_type=self._visit_type(type_exprs[-1]) if type_exprs else HirPrimitiveType(kind=PrimitiveKind.NONETYPE),
            )

        if hasattr(ctx, "type_primary") and ctx.type_primary():
            return self._visit_type_name(ctx.type_primary().getText())

        return self._visit_type_name(text)

    def _visit_array_type_term(self, ctx, type_exprs) -> HirArrayType:
        size = "..."
        exprs = ctx.expr() if hasattr(ctx, "expr") else []
        if exprs and not isinstance(exprs, list):
            exprs = [exprs]
        if exprs:
            size = self.visit(exprs[0])
        return HirArrayType(inner=self._visit_type(type_exprs[0]), size=size)

    def _visit_type_name(self, name: str) -> HirType:
        primitive = PRIMITIVE_TYPES.get(name)
        if primitive is not None:
            return HirPrimitiveType(kind=primitive)
        return HirUnresolvedType(name=name)
