"""Closed interface ABI parameter checks and variant coercion."""

from __future__ import annotations

from typing import TypeIs, override

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirGenericParam,
    HirIListType,
    HirListType,
    HirParam,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefType,
)
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)
from cyc.hir.type_identity import std_container_type_args

__all__: list[str] = ["ClosedInterfaceCallMixin"]


class ClosedInterfaceCallMixin(CallExpressionInferenceMixinBase):
    """Encapsulate ABI checking, matching, and variant boxing for closed interface arguments."""

    @override
    def _check_interface_call_args_closed_abi(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None:
        param_offset = (
            1 if skip_self and func.params and func.params[0].name == "self" else 0
        )
        params = [
            p
            for p in self._callable_params(func, param_offset=param_offset)
            if not p.is_args and not p.is_kwargs
        ]
        for index, (param, arg) in enumerate(zip(params, call.args)):
            if param.type_annotation is None or arg.resolved_type is None:
                continue
            expected = self._resolve_type(param.type_annotation)
            actual = self._resolve_type(arg.resolved_type)
            reason = self._closed_interface_value_mismatch(expected, actual)
            if reason is not None:
                source_name = func.source_name or func.name
                raise self._type_error_cls(
                    f"{self._interface_callable_label(func)} {source_name} "
                    + f"parameter {param.name} has closed ABI type {expected}; "
                    + f"cannot pass {actual}: {reason}"
                )
            if isinstance(expected, HirVariantType) and (
                isinstance(arg, HirVariantConsExpr)
                or not isinstance(actual, HirVariantType)
            ):
                call.args[index] = self._box_closed_interface_variant_expr(
                    expected, arg
                )

    def _coerce_closed_interface_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
        source_name: str,
        source_label: str,
    ) -> HirExpression:
        if not param.type_annotation or not arg.resolved_type:
            return arg
        param_type = self._resolve_type(
            param.surface_type_annotation or param.type_annotation
        )
        generic_params = (
            generic_params
            if generic_params is not None
            else self._current_generic_params
        )
        if isinstance(param_type, HirUnresolvedType) and any(
            generic.name == param_type.name for generic in generic_params
        ):
            return arg
        protocol_type = param.protocol_annotation
        if protocol_type is not None:
            arg = self._coerce_protocol_value(protocol_type, arg)
            param_type = self._resolve_type(param.type_annotation)
        actual_type = arg.resolved_type
        if actual_type is None:
            return arg

        if isinstance(param_type, HirVariantType):
            reason = self._closed_interface_value_mismatch(
                param_type, actual_type
            )
            if reason is not None:
                self._raise_closed_interface_arg_error(
                    source_label,
                    source_name,
                    param,
                    param_type,
                    actual_type,
                    reason,
                )
            if isinstance(arg, HirVariantConsExpr) or not isinstance(
                self._resolve_type(actual_type), HirVariantType
            ):
                arg = self._box_closed_interface_variant_expr(param_type, arg)
        else:
            arg = self._coerce_argument_expr(arg, param_type)
            actual_type = arg.resolved_type
            if actual_type is None:
                return arg
            reason = self._closed_interface_value_mismatch(
                param_type, actual_type
            )
            if reason is not None:
                self._raise_closed_interface_arg_error(
                    source_label,
                    source_name,
                    param,
                    param_type,
                    actual_type,
                    reason,
                )

        self._check_function_value_runtime_escape(param_type, arg, context="argument")
        self._check_explicit_numeric_conversion_assignable(
            param_type, actual_type
        )
        return arg

    def _raise_closed_interface_arg_error(
        self,
        source_label: str,
        source_name: str,
        param: HirParam,
        expected: HirType,
        actual: HirType,
        reason: str,
    ) -> None:
        raise self._type_error_cls(
            f"{source_label} {source_name} parameter {param.name} has closed ABI type {expected}; "
            + f"cannot pass {actual}: {reason}"
        )

    def _interface_callable_label(self, func: HirFunction | None) -> str:
        if func is not None and func.interface_context == "module function":
            return "Interface function"
        return "Interface method"

    def _box_closed_interface_variant_expr(
        self, expected: HirVariantType, arg: HirExpression
    ) -> HirExpression:
        boxed = self._box_variant_expr(expected, arg)
        value_type = boxed.value.resolved_type
        if value_type is None:
            return boxed
        selected_index = self._select_closed_interface_variant_member(
            expected, value_type
        )
        if selected_index is None:
            return boxed
        boxed.selected_index = selected_index
        self._coerce_selected_ref_like_variant_member(boxed)
        return boxed

    def _select_closed_interface_variant_member(
        self, variant_type: HirVariantType, value_type: HirType
    ) -> int | None:
        value_type = self._resolve_type(value_type)
        for index, member in enumerate(variant_type.members):
            member = self._resolve_type(member)
            if self._is_class_value_type(member) and self._is_class_value_type(
                value_type
            ):
                if member.name == value_type.name:
                    return index
                continue
            try:
                self._check_assignable(member, value_type)
            except self._type_error_cls:
                continue
            if self._closed_interface_value_mismatch(member, value_type) is None:
                return index
        return None

    def _is_class_value_type(self, typ: HirType) -> TypeIs[HirUnresolvedType]:
        return isinstance(typ, HirUnresolvedType) and typ.name in self._classes

    def _closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        expected = self._resolve_type(expected)
        actual = self._resolve_type(actual)
        if isinstance(expected, HirConstType):
            return self._closed_interface_value_mismatch(expected.inner, actual)
        if isinstance(actual, HirConstType):
            return self._closed_interface_value_mismatch(expected, actual.inner)
        if isinstance(expected, HirUnresolvedType) and expected.name in self._classes:
            if (
                isinstance(actual, HirUnresolvedType)
                and actual.name in self._classes
                and expected.name != actual.name
            ):
                return (
                    "by-value class interface parameters require exact class storage; "
                    "use vref/ref/cref or variant for derived values"
                )
            return None
        if isinstance(expected, (HirRefType, HirCrefType, HirVrefType, HirFuncType)):
            return None
        if isinstance(expected, (HirListType, HirIListType)):
            actual_std_list = std_container_type_args(actual, self._classes, "list")
            if actual_std_list is not None:
                return self._closed_interface_value_mismatch(
                    expected.inner, actual_std_list[0]
                )
            if isinstance(actual, (HirListType, HirIListType)):
                if isinstance(actual.inner, HirUnresolvedType) and actual.inner.name == "?":
                    return None
                return self._closed_interface_value_mismatch(expected.inner, actual.inner)
        if isinstance(expected, HirSetType) and isinstance(actual, HirSetType):
            if isinstance(actual.inner, HirUnresolvedType) and actual.inner.name == "?":
                return None
            return self._closed_interface_value_mismatch(expected.inner, actual.inner)
        if isinstance(expected, HirDictType) and isinstance(actual, HirDictType):
            if isinstance(actual.key, HirUnresolvedType) and actual.key.name == "?":
                return None
            key_reason = self._closed_interface_value_mismatch(expected.key, actual.key)
            if key_reason is not None:
                return key_reason
            return self._closed_interface_value_mismatch(expected.value, actual.value)
        if isinstance(expected, HirTupleType) and isinstance(actual, HirTupleType):
            if len(expected.elements) != len(actual.elements):
                return None
            for expected_element, actual_element in zip(
                expected.elements, actual.elements
            ):
                reason = self._closed_interface_value_mismatch(
                    expected_element, actual_element
                )
                if reason is not None:
                    return reason
            return None
        if isinstance(expected, HirArrayType) and isinstance(actual, HirArrayType):
            return self._closed_interface_value_mismatch(expected.inner, actual.inner)
        if isinstance(expected, HirVariantType):
            if isinstance(actual, HirVariantType):
                if len(expected.members) != len(actual.members):
                    return None
                for expected_member, actual_member in zip(
                    expected.members, actual.members
                ):
                    reason = self._closed_interface_value_mismatch(
                        expected_member, actual_member
                    )
                    if reason is not None:
                        return reason
                return None
            for member in expected.members:
                try:
                    self._check_assignable(member, actual)
                except self._type_error_cls:
                    continue
                if self._closed_interface_value_mismatch(member, actual) is None:
                    return None
            return (
                "variant interface parameters require the selected member to have "
                "exact closed storage"
            )
        return None
