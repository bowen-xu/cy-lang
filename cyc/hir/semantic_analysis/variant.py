"""HIR helpers for Cy ``variant[...]`` / ``A | B`` values."""

from __future__ import annotations

from typing import Callable, Type

from cyc.hir.nodes import (
    HirExpression,
    HirCall,
    HirCrefType,
    HirFunction,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUnresolvedType,
    HirUnionType,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.type_normalization import normalize_variant_type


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
            variant_type = normalize_variant_type(typ, self._resolve_type)
            self._check_variant_runtime_members_supported(variant_type)
            return variant_type
        if isinstance(typ, HirUnionType):
            variant_type = normalize_variant_type(HirVariantType(members=typ.members), self._resolve_type)
            self._check_variant_runtime_members_supported(variant_type)
            return variant_type
        raise TypeError(f"Expected variant target type, got {typ}")

    def _check_variant_runtime_members_supported(self, variant_type: HirVariantType) -> None:
        for member in variant_type.members:
            member = self._resolve_type(member)
            if isinstance(member, HirUnresolvedType) and member.name in self._classes:
                raise self._type_error_cls(
                    f"variant class value member {member.name} is not supported yet; "
                    f"use variant[ref[{member.name}], ...], variant[vref[{member.name}], ...], "
                    "or keep the object outside the variant"
                )

    def _select_variant_member(self, variant_type: HirVariantType, value_type: HirType) -> int | None:
        self._check_variant_runtime_members_supported(variant_type)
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

    def _resolve_variant_method_call(self, expr: HirCall, obj_type: HirType | None) -> list[tuple[int, HirType, HirFunction]] | None:
        variant_type = self._resolve_type(obj_type) if obj_type is not None else None
        if not isinstance(variant_type, HirVariantType):
            return None
        cases: list[tuple[int, HirType, HirFunction]] = []
        return_type: HirType | None = None
        for index, member_type in enumerate(variant_type.members):
            member_type = self._resolve_type(member_type)
            owner_type = member_type
            if isinstance(owner_type, (HirRefType, HirCrefType, HirVrefType)):
                owner_type = self._resolve_type(owner_type.inner)
            if not isinstance(owner_type, HirUnresolvedType) or owner_type.name not in self._classes:
                raise self._type_error_cls(f"variant member {member_type} has no method {expr.callee.name}")
            cls = self._classes[owner_type.name]
            call = HirCall(callee=HirNameRef(name=expr.callee.name), args=expr.args, kwargs=expr.kwargs)
            method = self._resolve_method_by_call(cls, expr.callee.name, call)
            if method is None:
                raise self._type_error_cls(f"variant member {member_type} has no method {expr.callee.name}")
            self._coerce_call_args(call, method, skip_self=True)
            self._check_call_kwargs(method, call)
            method_return = self._resolve_type(method.return_type) if method.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            if return_type is None:
                return_type = method_return
            else:
                self._check_assignable(return_type, method_return)
                self._check_assignable(method_return, return_type)
            cases.append((index, member_type, method))
        return cases
