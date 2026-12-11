"""Self-contained responsibility closure for HIR tuple type inference."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cyc.hir.nodes import (
    HirPrimitiveType,
    HirTupleType,
    HirType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.type_identity import semantic_types_equal

__all__: list[str] = ["TupleTypeInferenceAnalyzer", "TupleTypeInferenceHost"]


class TupleTypeInferenceHost(Protocol):
    """Declare the minimal semantic capabilities required by the tuple analyzer."""

    @property
    def type_error_cls(self) -> type[Exception]:
        """Return the type error exception class."""
        ...

    def resolve_tuple_element_type(self, typ: HirType) -> HirType | None:
        """Resolve a tuple element type."""
        ...

    def check_tuple_element_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability of a tuple element."""
        ...


@dataclass(slots=True)
class TupleTypeInferenceAnalyzer:
    """Own tuple homogeneity, iteration value type, and variant fallback inference."""

    host: TupleTypeInferenceHost

    def homogeneous_lvalue_type(self, typ: HirTupleType) -> HirType | None:
        """Return the homogeneous element type of a tuple lvalue, or ``None`` if heterogeneous or empty."""

        if not typ.elements:
            return None
        element_type = self.host.resolve_tuple_element_type(typ.elements[0])
        for other_type in typ.elements[1:]:
            if not semantic_types_equal(
                element_type, self.host.resolve_tuple_element_type(other_type)
            ):
                return None
        return element_type

    def homogeneous_value_type(self, typ: HirTupleType) -> HirType:
        """Verify tuple elements are assignable to the first element's type and return it."""

        if not typ.elements:
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        element_type = typ.elements[0]
        for other_type in typ.elements[1:]:
            self.host.check_tuple_element_assignable(element_type, other_type)
        return element_type

    def iter_value_type(self, typ: HirTupleType) -> HirType:
        """Infer the tuple iterator value type, falling back to variant for heterogeneous tuples."""

        if not typ.elements:
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        try:
            return self.homogeneous_value_type(typ)
        except self.host.type_error_cls:
            return HirVariantType(members=list(typ.elements))
