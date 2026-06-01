"""HIR helpers for Cy ``variant[...]`` / ``A | B`` values."""

from __future__ import annotations

from typing import Callable, Type

from cyc.hir.nodes import (
    HirExpression,
    HirType,
    HirUnionType,
    HirVariantConsExpr,
    HirVariantType,
)


class VariantTypeSupportMixin:
    """Shared variant helpers for semantic analysis.

    The mixin expects the host class to provide ``_resolve_type``,
    ``_check_assignable``, and ``_infer_expr``.
    """

    _resolve_type: Callable[[HirType], HirType]
    _check_assignable: Callable[[HirType, HirType], None]
    _infer_expr: Callable[[HirExpression], None]
    _type_error_cls: Type[Exception] = TypeError

    def _is_variant_target(self, typ: HirType) -> bool:
        typ = self._resolve_type(typ)
        return isinstance(typ, (HirVariantType, HirUnionType))

    def _variant_target_type(self, typ: HirType) -> HirVariantType:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirVariantType):
            return typ
        if isinstance(typ, HirUnionType):
            return HirVariantType(members=typ.members)
        raise TypeError(f"Expected variant target type, got {typ}")

    def _select_variant_member(self, variant_type: HirVariantType, value_type: HirType) -> int | None:
        for index, member in enumerate(variant_type.members):
            try:
                self._check_assignable(member, value_type)
            except self._type_error_cls:
                continue
            return index
        return None

    def _box_variant_expr(self, target_type: HirType, value: HirExpression) -> HirVariantConsExpr:
        value_type = self._resolve_type(value.resolved_type)
        if isinstance(value_type, HirVariantType):
            self._check_assignable(self._variant_target_type(target_type), value_type)
            return value

        boxed = HirVariantConsExpr(
            variant_type=self._variant_target_type(target_type),
            value=value,
        )
        self._infer_expr(boxed)
        return boxed
