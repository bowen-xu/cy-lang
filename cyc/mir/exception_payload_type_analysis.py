"""Analyze propagation patterns of exception payload references across expressions and types."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirClass,
    HirCrefType,
    HirDictLiteral,
    HirExpression,
    HirFuncType,
    HirListLiteral,
    HirNameRef,
    HirRefType,
    HirSetLiteral,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.traversal import direct_hir_children
from cyc.hir.type_identity import std_container_type_args
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_record_queries import expression_references_names

__all__: list[str] = ["ExceptionPayloadTypeAnalysisMixin"]


class ExceptionPayloadTypeAnalysisMixin:
    """Identify payload-referencing container literals and recursive type boundaries."""

    def _expr_is_payload_ref_container_literal(
        self: ExceptionAnalysisHost,
        expr: HirExpression | None,
        payload_ref_names: set[str],
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in payload_ref_names
        if isinstance(expr, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            return any(
                expression_references_names(self, element, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(
                    element,
                    payload_ref_names,
                )
                for element in expr.elements
            )
        if isinstance(expr, HirArrayConsExpr):
            return any(
                expression_references_names(self, element, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(
                    element,
                    payload_ref_names,
                )
                for element in (expr.elements or [])
            )
        if isinstance(expr, HirDictLiteral):
            return any(
                expression_references_names(self, key, payload_ref_names)
                or expression_references_names(self, value, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(key, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(value, payload_ref_names)
                for key, value in expr.entries
            )
        return False

    def _type_contains_ref_to_user_exception_class(
        self: ExceptionAnalysisHost,
        typ: HirType | None,
        class_name: str,
        visiting: set[int] | None = None,
    ) -> bool:
        canonical_type = self._canonical_type(typ)
        if canonical_type is None:
            return False
        active_type_ids: set[int] = set() if visiting is None else visiting
        type_id = id(canonical_type)
        if type_id in active_type_ids:
            return False
        active_type_ids.add(type_id)
        if isinstance(canonical_type, (HirRefType, HirCrefType)):
            inner = self._canonical_type(canonical_type.inner)
            if isinstance(inner, HirUnresolvedType) and inner.name == class_name:
                return True
            return self._type_contains_ref_to_user_exception_class(
                inner,
                class_name,
                active_type_ids,
            )
        child_types = _payload_child_types(canonical_type, self._classes)
        return any(
            self._type_contains_ref_to_user_exception_class(
                child,
                class_name,
                active_type_ids,
            )
            for child in child_types
        )


def _payload_child_types(
    typ: HirType,
    classes: dict[str, HirClass],
) -> tuple[HirType, ...]:
    """Return subtypes within a type that may still carry payload references."""

    if isinstance(typ, HirArrayType):
        return (typ.inner,)
    if isinstance(typ, HirTupleType):
        return tuple(typ.elements)
    if is_variant_family_type(typ):
        return tuple(typ.members)
    if isinstance(typ, HirFuncType):
        return (
            tuple(typ.params)
            if typ.return_type is None
            else (*typ.params, typ.return_type)
        )
    for template_name in ("list", "dict", "set"):
        args = std_container_type_args(typ, classes, template_name)
        if args is not None:
            return args
    return tuple(
        child for child in direct_hir_children(typ) if isinstance(child, HirType)
    )
