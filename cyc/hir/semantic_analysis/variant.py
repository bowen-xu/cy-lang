"""HIR helpers for Cy ``variant[...]`` / ``A | B`` values."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast, override

from cyc.hir.call_resolution import (
    lookup_method_overloads,
    resolve_call_overload,
)
from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAttr,
    HirCall,
    HirConstType,
    HirCrefExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirGenericClassType,
    HirIListType,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirPrimitiveType,
    HirPtrType,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirSetType,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.type_identity import std_container_type_args
from cyc.hir.type_normalization import normalize_variant_type

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.variant_host import VariantTypeSupportHost

    _VariantTypeSupportHostBase = VariantTypeSupportHost
else:

    class _VariantTypeSupportHostBase:
        pass


__all__: list[str] = ["VariantTypeSupportMixin"]


class VariantTypeSupportMixin(_VariantTypeSupportHostBase):
    """Shared variant helpers for semantic analysis.

    The mixin expects the host class to provide ``_resolve_type``,
    ``_check_assignable``, and ``_infer_expr``.
    """

    _type_error_cls: type[Exception] = TypeError

    def _is_variant_target(self, typ: HirType) -> bool:
        typ = self._resolve_type(typ)
        return isinstance(typ, (HirVariantType, HirUnionType))

    @override
    def _variant_target_type(self, typ: HirType) -> HirVariantType:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirVariantType):
            variant_type = normalize_variant_type(typ, self._resolve_type)
            return variant_type
        if isinstance(typ, HirUnionType):
            variant_type = normalize_variant_type(
                HirVariantType(members=typ.members), self._resolve_type
            )
            return variant_type
        raise TypeError(f"Expected variant target type, got {typ}")

    def _storage_type_context(self, typ: HirType) -> HirType:
        if isinstance(typ, HirIListType):
            raise self._type_error_cls(
                "ilist[T] is only valid as a callable parameter type"
            )
        if isinstance(typ, HirUnresolvedType):
            resolved = self._resolve_type(typ)
            if resolved is not typ:
                return self._storage_type_context(resolved)
            return resolved
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [
                self._storage_type_context(arg) for arg in typ.type_args
            ]
            return self._resolve_type(typ)
        if isinstance(typ, HirUnionType):
            return normalize_variant_type(
                HirVariantType(
                    members=[
                        self._storage_type_context(member) for member in typ.members
                    ]
                ),
                self._resolve_type,
            )
        if isinstance(typ, HirVariantType):
            typ.members = [self._storage_type_context(member) for member in typ.members]
            return normalize_variant_type(typ, self._resolve_type)
        if isinstance(typ, HirListType):
            typ.inner = self._storage_type_context(typ.inner)
            return self._resolve_type(typ)
        if isinstance(typ, HirDictType):
            typ.key = self._storage_type_context(typ.key)
            typ.value = self._storage_type_context(typ.value)
            return self._resolve_type(typ)
        if isinstance(typ, HirSetType):
            typ.inner = self._storage_type_context(typ.inner)
            return self._resolve_type(typ)
        if isinstance(typ, HirTupleType):
            typ.elements = [
                self._storage_type_context(element) for element in typ.elements
            ]
            return self._resolve_type(typ)
        if isinstance(typ, HirArrayType):
            typ.inner = self._storage_type_context(typ.inner)
            return self._resolve_type(typ)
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
            typ.inner = self._storage_type_context(typ.inner)
            return self._resolve_type(typ)
        if isinstance(typ, HirFuncType):
            typ.return_type = (
                self._storage_type_context(typ.return_type) if typ.return_type else None
            )
            return self._resolve_type(typ)
        typ = self._resolve_type(typ)
        if isinstance(typ, HirIListType):
            raise self._type_error_cls(
                "ilist[T] is only valid as a callable parameter type"
            )
        return typ

    @override
    def _select_variant_member(
        self, variant_type: HirVariantType, value_type: HirType
    ) -> int | None:
        for index, member in enumerate(variant_type.members):
            try:
                self._check_assignable(member, value_type)
            except self._type_error_cls:
                continue
            return index
        return None

    def _box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        value = self._coerce_variant_type_object_value(target_type, value)
        resolved_type = value.resolved_type
        if resolved_type is None:
            raise self._type_error_cls("Variant value has no resolved type")
        value_type = self._resolve_type(resolved_type)
        if isinstance(value_type, HirVariantType):
            self._check_assignable(self._variant_target_type(target_type), value_type)
            return cast(HirVariantConsExpr, value)

        variant_type = self._variant_target_type(target_type)
        boxed = HirVariantConsExpr(
            variant_type=variant_type,
            value=value,
        )
        self._infer_expr(boxed)
        if (
            boxed.selected_index is not None
            and isinstance(
                boxed.value, (HirListLiteral, HirDictLiteral, HirSetLiteral)
            )
        ):
            selected_member = boxed.variant_type.members[boxed.selected_index]
            boxed.value = self._coerce_storage_value(boxed.value, selected_member)
        self._coerce_selected_ref_like_variant_member(boxed)
        return boxed

    def _coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        selected_index = expr.selected_index
        if selected_index is None:
            raise self._type_error_cls("Variant constructor has no selected member")
        selected_member = expr.variant_type.members[selected_index]
        selected_member_type = self._resolve_type(selected_member)
        if isinstance(expr.value, HirRefExpr) and isinstance(
            selected_member_type, HirRefType
        ):
            expr.value.expected_reference_type = selected_member_type
        if not isinstance(selected_member_type, HirCrefType):
            return
        if isinstance(expr.value, HirCrefExpr):
            expr.value.expected_reference_type = selected_member_type
            return
        expr.value = self._bind_cref_argument(expr.value, selected_member_type)
        if isinstance(expr.value, (HirRefExpr, HirCrefExpr)):
            expr.value.expected_reference_type = selected_member_type
        expr.resolved_type = None
        self._infer_expr(expr)

    def _coerce_variant_type_object_value(
        self, target_type: HirType, value: HirExpression
    ) -> HirExpression:
        variant_type = self._variant_target_type(target_type)
        if not any(
            isinstance(self._resolve_type(member), HirTypeObjectType)
            for member in variant_type.members
        ):
            return value
        for member in variant_type.members:
            member_type = self._resolve_type(member)
            if not isinstance(member_type, HirTypeObjectType):
                continue
            coerced = self._coerce_type_object_value(value, member_type)
            if coerced is not value:
                value = coerced
            resolved_type = value.resolved_type
            if resolved_type is not None and isinstance(
                self._resolve_type(resolved_type), HirTypeObjectType
            ):
                return value
        return value

    def _coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        expected_type = self._resolve_type(expected_type)
        if isinstance(expr, HirListLiteral):
            if isinstance(expected_type, HirListType):
                expr.elements = [
                    self._coerce_storage_value(element, expected_type.inner)
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirIListType):
                list_type = self._resolve_type(HirListType(inner=expected_type.inner))
                expr.elements = [
                    self._coerce_storage_value(element, expected_type.inner)
                    for element in expr.elements
                ]
                expr.resolved_type = list_type
                return expr
            list_args = std_container_type_args(expected_type, self._classes, "list")
            if list_args is not None:
                expr.elements = [
                    self._coerce_storage_value(element, list_args[0])
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirCrefType):
                inner_list_args = std_container_type_args(
                    expected_type.inner, self._classes, "list"
                )
                if inner_list_args is not None:
                    expr = self._coerce_storage_value(expr, expected_type.inner)
                    return self._coerce_argument_expr(expr, expected_type)
        if isinstance(expr, HirDictLiteral):
            if isinstance(expected_type, HirDictType):
                expr.entries = [
                    (
                        self._coerce_storage_value(key, expected_type.key),
                        self._coerce_storage_value(value, expected_type.value),
                    )
                    for key, value in expr.entries
                ]
                expr.resolved_type = expected_type
                return expr
            dict_args = std_container_type_args(expected_type, self._classes, "dict")
            if dict_args is not None:
                expr.entries = [
                    (
                        self._coerce_storage_value(key, dict_args[0]),
                        self._coerce_storage_value(value, dict_args[1]),
                    )
                    for key, value in expr.entries
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirCrefType):
                inner_dict_args = std_container_type_args(
                    expected_type.inner, self._classes, "dict"
                )
                if inner_dict_args is not None:
                    expr = self._coerce_storage_value(expr, expected_type.inner)
                    return self._coerce_argument_expr(expr, expected_type)
        if isinstance(expr, HirSetLiteral):
            if isinstance(expected_type, HirSetType):
                expr.elements = [
                    self._coerce_storage_value(element, expected_type.inner)
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            set_args = std_container_type_args(expected_type, self._classes, "set")
            if set_args is not None:
                expr.elements = [
                    self._coerce_storage_value(element, set_args[0])
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirCrefType):
                inner_set_args = std_container_type_args(
                    expected_type.inner, self._classes, "set"
                )
                if inner_set_args is not None:
                    expr = self._coerce_storage_value(expr, expected_type.inner)
                    return self._coerce_argument_expr(expr, expected_type)
        if isinstance(expr, HirTupleLiteral) and isinstance(
            expected_type, HirTupleType
        ):
            if len(expr.elements) == len(expected_type.elements):
                expr.elements = [
                    self._coerce_storage_value(element, element_type)
                    for element, element_type in zip(
                        expr.elements, expected_type.elements
                    )
                ]
                expr.resolved_type = expected_type
            return expr
        if isinstance(expr, HirArrayConsExpr) and isinstance(
            expected_type, HirArrayType
        ):
            expr.elements = [
                self._coerce_storage_value(element, expected_type.inner)
                for element in expr.elements
            ]
            expr.element_type = expected_type.inner
            actual_type = (
                self._resolve_type(expr.resolved_type)
                if expr.resolved_type is not None
                else None
            )
            if (
                isinstance(actual_type, HirArrayType)
                and self._resolve_array_size(expected_type.size) == "..."
            ):
                expected_type.size = actual_type.size
            expr.resolved_type = expected_type
            return expr
        if isinstance(expr, HirRefExpr) and isinstance(expected_type, HirRefType):
            expr.expected_reference_type = expected_type
        if isinstance(expr, HirCrefExpr) and isinstance(expected_type, HirCrefType):
            expr.expected_reference_type = expected_type
        return self._coerce_argument_expr(expr, expected_type)

    def _infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        expected_type = self._resolve_type(expected_type)
        if isinstance(expr, HirListLiteral):
            if isinstance(expected_type, HirListType):
                expr.elements = [
                    self._infer_and_coerce_storage_child(element, expected_type.inner)
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirIListType):
                list_type = self._resolve_type(HirListType(inner=expected_type.inner))
                expr.elements = [
                    self._infer_and_coerce_storage_child(element, expected_type.inner)
                    for element in expr.elements
                ]
                expr.resolved_type = list_type
                return expr
            list_args = std_container_type_args(expected_type, self._classes, "list")
            if list_args is not None:
                expr.elements = [
                    self._infer_and_coerce_storage_child(element, list_args[0])
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirCrefType):
                inner_list_args = std_container_type_args(
                    expected_type.inner, self._classes, "list"
                )
                if inner_list_args is not None:
                    return self._infer_storage_expr(expr, expected_type.inner)
        if isinstance(expr, HirDictLiteral):
            if isinstance(expected_type, HirDictType):
                self._check_hashable_runtime_type(expected_type.key, "dict key")
                expr.entries = [
                    (
                        self._infer_and_coerce_storage_child(key, expected_type.key),
                        self._infer_and_coerce_storage_child(
                            value, expected_type.value
                        ),
                    )
                    for key, value in expr.entries
                ]
                expr.resolved_type = expected_type
                return expr
            dict_args = std_container_type_args(expected_type, self._classes, "dict")
            if dict_args is not None:
                self._check_hashable_runtime_type(dict_args[0], "dict key")
                expr.entries = [
                    (
                        self._infer_and_coerce_storage_child(key, dict_args[0]),
                        self._infer_and_coerce_storage_child(value, dict_args[1]),
                    )
                    for key, value in expr.entries
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirCrefType):
                inner_dict_args = std_container_type_args(
                    expected_type.inner, self._classes, "dict"
                )
                if inner_dict_args is not None:
                    return self._infer_storage_expr(expr, expected_type.inner)
        if isinstance(expr, HirSetLiteral):
            if isinstance(expected_type, HirSetType):
                self._check_hashable_runtime_type(expected_type.inner, "set element")
                expr.elements = [
                    self._infer_and_coerce_storage_child(element, expected_type.inner)
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            set_args = std_container_type_args(expected_type, self._classes, "set")
            if set_args is not None:
                self._check_hashable_runtime_type(set_args[0], "set element")
                expr.elements = [
                    self._infer_and_coerce_storage_child(element, set_args[0])
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirCrefType):
                inner_set_args = std_container_type_args(
                    expected_type.inner, self._classes, "set"
                )
                if inner_set_args is not None:
                    return self._infer_storage_expr(expr, expected_type.inner)
        self._infer_expr(expr)
        return self._coerce_storage_value(expr, expected_type)

    def _infer_and_coerce_storage_child(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        expected_type = self._resolve_type(expected_type)
        if isinstance(expr, (HirListLiteral, HirDictLiteral, HirSetLiteral)):
            expr = self._infer_storage_expr(expr, expected_type)
        else:
            self._infer_expr(expr)
        expr = self._coerce_storage_value(expr, expected_type)
        if expr.resolved_type is None:
            raise self._type_error_cls("Variant storage value has no resolved type")
        self._check_assignable(expected_type, expr.resolved_type)
        return expr

    def _resolve_variant_method_call(
        self, expr: HirCall, obj_type: HirType | None
    ) -> list[tuple[int, HirType, HirFunction]] | None:
        if not isinstance(expr.callee, (HirNameRef, HirAttr)):
            return None
        variant_type = self._resolve_type(obj_type) if obj_type is not None else None
        if not isinstance(variant_type, HirVariantType):
            return None
        cases: list[tuple[int, HirType, HirFunction]] = []
        return_type: HirType | None = None
        for index, member_type in enumerate(variant_type.members):
            member_type = self._resolve_type(member_type)
            owner_type = member_type
            if isinstance(owner_type, HirTypeObjectType):
                inner_type = self._resolve_type(owner_type.inner)
                if (
                    not isinstance(inner_type, HirUnresolvedType)
                    or inner_type.name not in self._classes
                ):
                    raise self._type_error_cls(
                        f"variant member {member_type} has no static method {expr.callee.name}"
                    )
                cls = self._classes[inner_type.name]
                call = HirCall(
                    callee=HirNameRef(name=expr.callee.name),
                    args=expr.args,
                    kwargs=expr.kwargs,
                )
                method_overloads = lookup_method_overloads(
                    cls,
                    expr.callee.name,
                    self._classes,
                    predicate=lambda func: (
                        decorators_mark_staticmethod(func.decorator_calls)
                        and not func.is_ellipsis_body
                    ),
                )
                if method_overloads is None:
                    method = cls.method_definitions.get(expr.callee.name)
                    if (
                        method is None
                        or not decorators_mark_staticmethod(method.decorator_calls)
                        or method.is_ellipsis_body
                    ):
                        raise self._type_error_cls(
                            f"variant member {member_type} has no static method {expr.callee.name}"
                        )
                else:
                    method = resolve_call_overload(
                        method_overloads,
                        f"{inner_type.name}.{expr.callee.name}",
                        call,
                        resolve_type=self._resolve_type,
                        check_assignable=self._check_assignable,
                        error_type=self._type_error_cls,
                    )
                self._coerce_call_args(call, method)
                self._check_call_kwargs(method, call)
                if method.is_interface_abi:
                    self._check_interface_call_args_closed_abi(call, method)
                method_return = (
                    self._resolve_type(method.return_type)
                    if method.return_type
                    else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
                )
                if return_type is None:
                    return_type = method_return
                else:
                    self._check_assignable(return_type, method_return)
                    self._check_assignable(method_return, return_type)
                cases.append((index, member_type, method))
                continue
            if isinstance(owner_type, (HirRefType, HirCrefType, HirVrefType)):
                owner_type = self._resolve_type(owner_type.inner)
            if (
                not isinstance(owner_type, HirUnresolvedType)
                or owner_type.name not in self._classes
            ):
                raise self._type_error_cls(
                    f"variant member {member_type} has no method {expr.callee.name}"
                )
            cls = self._classes[owner_type.name]
            call = HirCall(
                callee=HirNameRef(name=expr.callee.name),
                args=expr.args,
                kwargs=expr.kwargs,
            )
            method = self._resolve_method_by_call(cls, expr.callee.name, call)
            if method is None:
                raise self._type_error_cls(
                    f"variant member {member_type} has no method {expr.callee.name}"
                )
            self._coerce_call_args(call, method, skip_self=True)
            self._check_call_kwargs(method, call)
            method_return = (
                self._resolve_type(method.return_type)
                if method.return_type
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            )
            if return_type is None:
                return_type = method_return
            else:
                self._check_assignable(return_type, method_return)
                self._check_assignable(method_return, return_type)
            cases.append((index, member_type, method))
        return cases
