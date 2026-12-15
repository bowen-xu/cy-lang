"""HIR variant/union target normalization owned by semantic session."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, cast

from cyc.hir.call_resolution import lookup_method_overloads, resolve_call_overload
from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAttr,
    HirCall,
    HirClass,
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

__all__: list[str] = [
    "VariantTargetAnalyzer",
    "VariantTargetAnalyzerHost",
]


class VariantTargetAnalyzerHost(Protocol):
    """Declare the minimal semantic capabilities required by the variant target analyzer."""

    @property
    def type_error_cls(self) -> type[Exception]:
        """Return the type error exception class."""
        ...

    def resolve_variant_target_type(self, typ: HirType) -> HirType | None:
        """Resolve the variant target type."""
        ...

    def check_variant_member_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability of a variant member."""
        ...

    def coerce_variant_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert a variant argument expression."""
        ...

    def resolve_variant_array_size(self, size: object) -> int | str | None:
        """Resolve the variant array size."""
        ...

    def check_variant_hashable_runtime_type(self, typ: HirType, role: str) -> None:
        """Check hashability of a variant runtime type."""
        ...

    def infer_variant_expr(self, expr: HirExpression) -> None:
        """Infer a variant expression."""
        ...

    def coerce_variant_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert a variant type-object value."""
        ...

    def coerce_variant_member_type_object_value(
        self, expr: HirExpression, expected_type: HirTypeObjectType
    ) -> HirExpression:
        """Convert a variant value by a single type-object member."""
        ...

    def bind_variant_cref_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        """Bind a variant cref parameter."""
        ...

    def check_variant_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability of a variant target."""
        ...

    @property
    def variant_classes(self) -> dict[str, HirClass]:
        """Return the variant class index for the current module."""
        ...

    def coerce_variant_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None:
        """Convert variant call arguments."""
        ...

    def check_variant_call_kwargs(self, func: HirFunction, call: HirCall) -> None:
        """Check variant call keyword arguments."""
        ...

    def check_variant_interface_call_args(
        self, call: HirCall, func: HirFunction
    ) -> None:
        """Check variant interface call arguments."""
        ...

    def resolve_variant_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        """Resolve the method corresponding to a variant call."""
        ...


@dataclass(slots=True)
class VariantTargetAnalyzer:
    """Identify and normalize owning variant/union targets."""

    host: VariantTargetAnalyzerHost

    def _normalize_type(self, typ: HirType) -> HirType:
        """Return the non-null resolved type required for variant normalization."""

        resolved = self.host.resolve_variant_target_type(typ)
        if resolved is None:
            raise self.host.type_error_cls(f"Unresolved variant target type: {typ}")
        return resolved

    def is_variant_target(self, typ: HirType) -> bool:
        """Return whether a type is a storable target in the variant family."""

        resolved = self.host.resolve_variant_target_type(typ)
        return isinstance(resolved, (HirVariantType, HirUnionType))

    def target_type(self, typ: HirType) -> HirVariantType:
        """Normalize a variant or union target to ``HirVariantType``."""

        resolved = self.host.resolve_variant_target_type(typ)
        if isinstance(resolved, HirVariantType):
            return normalize_variant_type(resolved, self._normalize_type)
        if isinstance(resolved, HirUnionType):
            return normalize_variant_type(
                HirVariantType(members=resolved.members),
                self._normalize_type,
            )
        raise self.host.type_error_cls(f"Expected variant target type, got {resolved}")

    def select_member(
        self, variant_type: HirVariantType, value_type: HirType
    ) -> int | None:
        """Return the index of the first variant member that accepts the value type."""

        for index, member in enumerate(variant_type.members):
            try:
                self.host.check_variant_member_assignable(member, value_type)
            except self.host.type_error_cls:
                continue
            return index
        return None

    def storage_type_context(self, typ: HirType) -> HirType:
        """Recursively convert variant family and container elements to storage context."""

        if isinstance(typ, HirIListType):
            raise self.host.type_error_cls(
                "ilist[T] is only valid as a callable parameter type"
            )
        if isinstance(typ, HirUnresolvedType):
            resolved = self._normalize_type(typ)
            if resolved is not typ:
                return self.storage_type_context(resolved)
            return resolved
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [
                self.storage_type_context(arg) for arg in typ.type_args
            ]
            return self._normalize_type(typ)
        if isinstance(typ, HirUnionType):
            return normalize_variant_type(
                HirVariantType(
                    members=[self.storage_type_context(member) for member in typ.members]
                ),
                self._normalize_type,
            )
        if isinstance(typ, HirVariantType):
            typ.members = [self.storage_type_context(member) for member in typ.members]
            return normalize_variant_type(typ, self._normalize_type)
        if isinstance(typ, HirListType):
            typ.inner = self.storage_type_context(typ.inner)
            return self._normalize_type(typ)
        if isinstance(typ, HirDictType):
            typ.key = self.storage_type_context(typ.key)
            typ.value = self.storage_type_context(typ.value)
            return self._normalize_type(typ)
        if isinstance(typ, HirSetType):
            typ.inner = self.storage_type_context(typ.inner)
            return self._normalize_type(typ)
        if isinstance(typ, HirTupleType):
            typ.elements = [self.storage_type_context(element) for element in typ.elements]
            return self._normalize_type(typ)
        if isinstance(typ, HirArrayType):
            typ.inner = self.storage_type_context(typ.inner)
            return self._normalize_type(typ)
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
            typ.inner = self.storage_type_context(typ.inner)
            return self._normalize_type(typ)
        if isinstance(typ, HirFuncType):
            typ.return_type = (
                self.storage_type_context(typ.return_type)
                if typ.return_type is not None
                else None
            )
            return self._normalize_type(typ)
        typ = self._normalize_type(typ)
        if isinstance(typ, HirIListType):
            raise self.host.type_error_cls(
                "ilist[T] is only valid as a callable parameter type"
            )
        return typ

    def coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Recursively rewrite container, reference, and array expressions for the storage target."""

        expected_type = self._normalize_type(expected_type)
        classes = self.host.variant_classes
        if isinstance(expr, HirListLiteral):
            if isinstance(expected_type, HirListType):
                expr.elements = [
                    self.coerce_storage_value(element, expected_type.inner)
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirIListType):
                list_type = self._normalize_type(HirListType(inner=expected_type.inner))
                expr.elements = [
                    self.coerce_storage_value(element, expected_type.inner)
                    for element in expr.elements
                ]
                expr.resolved_type = list_type
                return expr
            list_args = std_container_type_args(expected_type, classes, "list")
            if list_args is not None:
                expr.elements = [
                    self.coerce_storage_value(element, list_args[0])
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirCrefType):
                inner_list_args = std_container_type_args(
                    expected_type.inner, classes, "list"
                )
                if inner_list_args is not None:
                    expr = self.coerce_storage_value(expr, expected_type.inner)
                    return self.host.coerce_variant_argument_expr(expr, expected_type)
        if isinstance(expr, HirDictLiteral):
            if isinstance(expected_type, HirDictType):
                expr.entries = [
                    (
                        self.coerce_storage_value(key, expected_type.key),
                        self.coerce_storage_value(value, expected_type.value),
                    )
                    for key, value in expr.entries
                ]
                expr.resolved_type = expected_type
                return expr
            dict_args = std_container_type_args(expected_type, classes, "dict")
            if dict_args is not None:
                expr.entries = [
                    (
                        self.coerce_storage_value(key, dict_args[0]),
                        self.coerce_storage_value(value, dict_args[1]),
                    )
                    for key, value in expr.entries
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirCrefType):
                inner_dict_args = std_container_type_args(
                    expected_type.inner, classes, "dict"
                )
                if inner_dict_args is not None:
                    expr = self.coerce_storage_value(expr, expected_type.inner)
                    return self.host.coerce_variant_argument_expr(expr, expected_type)
        if isinstance(expr, HirSetLiteral):
            if isinstance(expected_type, HirSetType):
                expr.elements = [
                    self.coerce_storage_value(element, expected_type.inner)
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            set_args = std_container_type_args(expected_type, classes, "set")
            if set_args is not None:
                expr.elements = [
                    self.coerce_storage_value(element, set_args[0])
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirCrefType):
                inner_set_args = std_container_type_args(
                    expected_type.inner, classes, "set"
                )
                if inner_set_args is not None:
                    expr = self.coerce_storage_value(expr, expected_type.inner)
                    return self.host.coerce_variant_argument_expr(expr, expected_type)
        if isinstance(expr, HirTupleLiteral) and isinstance(expected_type, HirTupleType):
            if len(expr.elements) == len(expected_type.elements):
                expr.elements = [
                    self.coerce_storage_value(element, element_type)
                    for element, element_type in zip(
                        expr.elements, expected_type.elements
                    )
                ]
                expr.resolved_type = expected_type
            return expr
        if isinstance(expr, HirArrayConsExpr) and isinstance(expected_type, HirArrayType):
            expr.elements = [
                self.coerce_storage_value(element, expected_type.inner)
                for element in expr.elements
            ]
            expr.element_type = expected_type.inner
            actual_type = (
                self._normalize_type(expr.resolved_type)
                if expr.resolved_type is not None
                else None
            )
            if (
                isinstance(actual_type, HirArrayType)
                and self.host.resolve_variant_array_size(expected_type.size) == "..."
            ):
                expected_type.size = actual_type.size
            expr.resolved_type = expected_type
            return expr
        if isinstance(expr, HirRefExpr) and isinstance(expected_type, HirRefType):
            expr.expected_reference_type = expected_type
        if isinstance(expr, HirCrefExpr) and isinstance(expected_type, HirCrefType):
            expr.expected_reference_type = expected_type
        return self.host.coerce_variant_argument_expr(expr, expected_type)

    def infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Infer and then recursively coerce a storage expression."""

        expected_type = self._normalize_type(expected_type)
        classes = self.host.variant_classes
        if isinstance(expr, HirListLiteral):
            if isinstance(expected_type, HirListType):
                expr.elements = [
                    self.infer_and_coerce_storage_child(element, expected_type.inner)
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirIListType):
                list_type = self._normalize_type(HirListType(inner=expected_type.inner))
                expr.elements = [
                    self.infer_and_coerce_storage_child(element, expected_type.inner)
                    for element in expr.elements
                ]
                expr.resolved_type = list_type
                return expr
            list_args = std_container_type_args(expected_type, classes, "list")
            if list_args is not None:
                expr.elements = [
                    self.infer_and_coerce_storage_child(element, list_args[0])
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirCrefType):
                inner_list_args = std_container_type_args(
                    expected_type.inner, classes, "list"
                )
                if inner_list_args is not None:
                    return self.infer_storage_expr(expr, expected_type.inner)
        if isinstance(expr, HirDictLiteral):
            if isinstance(expected_type, HirDictType):
                self.host.check_variant_hashable_runtime_type(
                    expected_type.key, "dict key"
                )
                expr.entries = [
                    (
                        self.infer_and_coerce_storage_child(key, expected_type.key),
                        self.infer_and_coerce_storage_child(
                            value, expected_type.value
                        ),
                    )
                    for key, value in expr.entries
                ]
                expr.resolved_type = expected_type
                return expr
            dict_args = std_container_type_args(expected_type, classes, "dict")
            if dict_args is not None:
                self.host.check_variant_hashable_runtime_type(dict_args[0], "dict key")
                expr.entries = [
                    (
                        self.infer_and_coerce_storage_child(key, dict_args[0]),
                        self.infer_and_coerce_storage_child(value, dict_args[1]),
                    )
                    for key, value in expr.entries
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirCrefType):
                inner_dict_args = std_container_type_args(
                    expected_type.inner, classes, "dict"
                )
                if inner_dict_args is not None:
                    return self.infer_storage_expr(expr, expected_type.inner)
        if isinstance(expr, HirSetLiteral):
            if isinstance(expected_type, HirSetType):
                self.host.check_variant_hashable_runtime_type(
                    expected_type.inner, "set element"
                )
                expr.elements = [
                    self.infer_and_coerce_storage_child(element, expected_type.inner)
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            set_args = std_container_type_args(expected_type, classes, "set")
            if set_args is not None:
                self.host.check_variant_hashable_runtime_type(
                    set_args[0], "set element"
                )
                expr.elements = [
                    self.infer_and_coerce_storage_child(element, set_args[0])
                    for element in expr.elements
                ]
                expr.resolved_type = expected_type
                return expr
            if isinstance(expected_type, HirCrefType):
                inner_set_args = std_container_type_args(
                    expected_type.inner, classes, "set"
                )
                if inner_set_args is not None:
                    return self.infer_storage_expr(expr, expected_type.inner)
        self.host.infer_variant_expr(expr)
        return self.coerce_storage_value(expr, expected_type)

    def infer_and_coerce_storage_child(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Infer a storage child and verify its final resolved type."""

        expected_type = self._normalize_type(expected_type)
        if isinstance(expr, (HirListLiteral, HirDictLiteral, HirSetLiteral)):
            expr = self.infer_storage_expr(expr, expected_type)
        else:
            self.host.infer_variant_expr(expr)
        expr = self.coerce_storage_value(expr, expected_type)
        if expr.resolved_type is None:
            raise self.host.type_error_cls("Variant storage value has no resolved type")
        resolved_type = self._normalize_type(expr.resolved_type)
        self.host.check_variant_member_assignable(expected_type, resolved_type)
        return expr

    def box_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """Wrap an expression into the target variant and adjust ref-like members."""

        value = self._coerce_variant_type_object_members(value, target_type)
        resolved_type = value.resolved_type
        if resolved_type is None:
            raise self.host.type_error_cls("Variant value has no resolved type")
        value_type = self._normalize_type(resolved_type)
        if isinstance(value_type, HirVariantType):
            self.host.check_variant_assignable(self.target_type(target_type), value_type)
            return cast(HirVariantConsExpr, value)

        boxed = HirVariantConsExpr(
            variant_type=self.target_type(target_type),
            value=value,
        )
        self.host.infer_variant_expr(boxed)
        if (
            boxed.selected_index is not None
            and isinstance(
                boxed.value, (HirListLiteral, HirDictLiteral, HirSetLiteral)
            )
        ):
            selected_member = boxed.variant_type.members[boxed.selected_index]
            boxed.value = self.coerce_storage_value(boxed.value, selected_member)
        self.coerce_selected_ref_like_variant_member(boxed)
        return boxed

    def _coerce_variant_type_object_members(
        self, value: HirExpression, target_type: HirType
    ) -> HirExpression:
        """Try converting a class alias value against each type-object member of the variant."""

        variant_type = self.target_type(target_type)
        if not any(
            isinstance(self._normalize_type(member), HirTypeObjectType)
            for member in variant_type.members
        ):
            return value
        for member in variant_type.members:
            member_type = self._normalize_type(member)
            if not isinstance(member_type, HirTypeObjectType):
                continue
            coerced = self.host.coerce_variant_member_type_object_value(
                value, member_type
            )
            if coerced is not value:
                value = coerced
            resolved_type = value.resolved_type
            if resolved_type is not None and isinstance(
                self._normalize_type(resolved_type), HirTypeObjectType
            ):
                return value
        return value

    def coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        """Set the expected type for the selected ref/cref member and re-infer."""

        selected_index = expr.selected_index
        if selected_index is None:
            raise self.host.type_error_cls("Variant constructor has no selected member")
        selected_member_type = self._normalize_type(
            expr.variant_type.members[selected_index]
        )
        if isinstance(expr.value, HirRefExpr) and isinstance(
            selected_member_type, HirRefType
        ):
            expr.value.expected_reference_type = selected_member_type
        if not isinstance(selected_member_type, HirCrefType):
            return
        if isinstance(expr.value, HirCrefExpr):
            expr.value.expected_reference_type = selected_member_type
            return
        expr.value = self.host.bind_variant_cref_argument(
            expr.value, selected_member_type
        )
        if isinstance(expr.value, (HirRefExpr, HirCrefExpr)):
            expr.value.expected_reference_type = selected_member_type
        expr.resolved_type = None
        self.host.infer_variant_expr(expr)

    def resolve_method_call(
        self, expr: HirCall, obj_type: HirType | None
    ) -> list[tuple[int, HirType, HirFunction]] | None:
        """Resolve same-named methods on each variant member and verify a common return type."""

        if not isinstance(expr.callee, (HirNameRef, HirAttr)):
            return None
        variant_type = (
            self.host.resolve_variant_target_type(obj_type)
            if obj_type is not None
            else None
        )
        if not isinstance(variant_type, HirVariantType):
            return None
        cases: list[tuple[int, HirType, HirFunction]] = []
        return_type: HirType | None = None
        for index, raw_member_type in enumerate(variant_type.members):
            member_type = self._normalize_type(raw_member_type)
            owner_type = member_type
            if isinstance(owner_type, HirTypeObjectType):
                inner_type = self._normalize_type(owner_type.inner)
                if not isinstance(inner_type, HirUnresolvedType) or (
                    inner_type.name not in self.host.variant_classes
                ):
                    raise self.host.type_error_cls(
                        f"variant member {member_type} has no static method {expr.callee.name}"
                    )
                cls = self.host.variant_classes[inner_type.name]
                call = HirCall(
                    callee=HirNameRef(name=expr.callee.name),
                    args=expr.args,
                    kwargs=expr.kwargs,
                )
                method_overloads = lookup_method_overloads(
                    cls,
                    expr.callee.name,
                    self.host.variant_classes,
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
                        raise self.host.type_error_cls(
                            f"variant member {member_type} has no static method {expr.callee.name}"
                        )
                else:
                    method = resolve_call_overload(
                        method_overloads,
                        f"{inner_type.name}.{expr.callee.name}",
                        call,
                        resolve_type=self._normalize_type,
                        check_assignable=self.host.check_variant_assignable,
                        error_type=self.host.type_error_cls,
                    )
                self.host.coerce_variant_call_args(call, method)
                self.host.check_variant_call_kwargs(method, call)
                if method.is_interface_abi:
                    self.host.check_variant_interface_call_args(call, method)
            else:
                if isinstance(owner_type, (HirRefType, HirCrefType, HirVrefType)):
                    owner_type = self._normalize_type(owner_type.inner)
                if not isinstance(owner_type, HirUnresolvedType) or (
                    owner_type.name not in self.host.variant_classes
                ):
                    raise self.host.type_error_cls(
                        f"variant member {member_type} has no method {expr.callee.name}"
                    )
                cls = self.host.variant_classes[owner_type.name]
                call = HirCall(
                    callee=HirNameRef(name=expr.callee.name),
                    args=expr.args,
                    kwargs=expr.kwargs,
                )
                method = self.host.resolve_variant_method_by_call(
                    cls, expr.callee.name, call
                )
                if method is None:
                    raise self.host.type_error_cls(
                        f"variant member {member_type} has no method {expr.callee.name}"
                    )
                self.host.coerce_variant_call_args(call, method, skip_self=True)
                self.host.check_variant_call_kwargs(method, call)
            method_return = (
                self._normalize_type(method.return_type)
                if method.return_type is not None
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            )
            if return_type is None:
                return_type = method_return
            else:
                self.host.check_variant_assignable(return_type, method_return)
                self.host.check_variant_assignable(method_return, return_type)
            cases.append((index, member_type, method))
        return cases
