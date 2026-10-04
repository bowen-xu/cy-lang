"""Tuple type helpers shared by HIR semantic analysis mixins."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from cyc.hir.nodes import (
    HirPrimitiveType,
    HirTupleType,
    HirType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.type_identity import semantic_types_equal

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.tuple_type_host import TupleTypeInferenceHost

    _TupleTypeInferenceHostBase = TupleTypeInferenceHost
else:

    class _TupleTypeInferenceHostBase:
        pass


__all__: list[str] = ["TupleTypeSupportMixin"]


class TupleTypeSupportMixin(_TupleTypeInferenceHostBase):
    """Shared tuple value/lvalue type helpers."""

    _type_error_cls: type[Exception] = TypeError

    def _tuple_homogeneous_lvalue_type(self, typ: HirTupleType) -> HirType | None:
        if not typ.elements:
            return None
        element_type = self._resolve_type(typ.elements[0])
        for other_type in typ.elements[1:]:
            if not semantic_types_equal(element_type, self._resolve_type(other_type)):
                return None
        return element_type

    def _homogeneous_tuple_value_type(self, typ: HirTupleType) -> HirType:
        if not typ.elements:
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        element_type = typ.elements[0]
        for other_type in typ.elements[1:]:
            self._check_assignable(element_type, other_type)
        return element_type

    def _tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        if not typ.elements:
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        try:
            return self._homogeneous_tuple_value_type(typ)
        except self._type_error_cls:
            return self._make_tuple_variant_type(typ)

    @override
    def _make_tuple_variant_type(self, typ: HirTupleType) -> HirType:
        return HirVariantType(members=list(typ.elements))
