"""Verify closed ABI type signatures for interface functions."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import cast, overload, override

import cyc.hir.decorators as hir_decorators
from cyc.hir.nodes import (
    HirArrayType,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
)
from cyc.hir.semantic_analysis.name_resolution_body_host import (
    BodyNameResolutionMixinBase,
)

__all__: list[str] = ["InterfaceSignatureNameResolutionMixin"]


_marks_static_method = cast(
    Callable[[object], bool],
    hir_decorators.decorators_mark_staticmethod,
)


def _message(*parts: str) -> str:
    return "".join(parts)


class InterfaceSignatureNameResolutionMixin(BodyNameResolutionMixinBase):
    """Close default generic types and reject open or unstable interface ABIs."""

    @override
    def _validate_interface_function_signature(
        self,
        function: HirFunction,
        *,
        context: str,
    ) -> None:
        source_name = function.source_name or function.name
        if context not in {"module function", "class method"}:
            raise self._name_error(
                f"@interface decorator is not supported on {context} {source_name}"
            )
        if context == "module function" and function.is_ellipsis_body:
            raise self._name_error(
                _message(
                    f"Interface function {source_name} is signature-only and has ",
                    "no implementation",
                )
            )
        if context == "class method" and source_name in {"__init__", "__del__"}:
            raise self._name_error(
                f"@interface cannot decorate lifecycle method {source_name}"
            )
        is_static_method = _marks_static_method(function.decorator_calls)
        if (
            context == "class method"
            and not is_static_method
            and (not function.params or function.params[0].name != "self")
        ):
            raise self._name_error(
                _message(
                    f"Interface method {source_name} must declare self or be ",
                    "marked @staticmethod",
                )
            )
        if function.generic_params:
            raise self._name_error(
                f"@interface cannot decorate generic function {source_name}"
            )
        skip_self = (
            context == "class method"
            and not is_static_method
            and bool(function.params)
            and function.params[0].name == "self"
        )
        value_parameters = function.params[1:] if skip_self else function.params
        label = (
            "Interface method" if context == "class method" else "Interface function"
        )
        closed_member_text = (
            "vtable/static interface members"
            if context == "class method"
            else "interface ABI functions"
        )
        for parameter in value_parameters:
            if parameter.is_args or parameter.is_kwargs:
                raise self._name_error(
                    _message(
                        f"{label} {source_name} cannot use *args or **kwargs; ",
                        f"{closed_member_text} require closed ABI signatures",
                    )
                )
            if parameter.type_annotation is None:
                raise self._name_error(
                    _message(
                        f"{label} {source_name} has open parameter ",
                        f"{parameter.name}; {closed_member_text} require closed ",
                        "ABI signatures",
                    )
                )
            parameter.type_annotation = self._close_interface_default_generic_type(
                parameter.type_annotation,
            )
            reason = self._interface_open_type_reason(parameter.type_annotation)
            if reason is not None:
                raise self._name_error(
                    _message(
                        f"{label} {source_name} has open parameter ",
                        f"{parameter.name}: {reason}; {closed_member_text} require ",
                        "closed ABI signatures",
                    )
                )
        if function.return_type is None:
            raise self._name_error(
                _message(
                    f"{label} {source_name} has open return type; ",
                    f"{closed_member_text} require explicit closed return ",
                    "annotations",
                )
            )
        function.return_type = self._close_interface_default_generic_type(
            function.return_type,
        )
        reason = self._interface_open_type_reason(function.return_type)
        if reason is not None:
            raise self._name_error(
                _message(
                    f"{label} {source_name} has open return type: {reason}; ",
                    f"{closed_member_text} require closed ABI signatures",
                )
            )

    @overload
    def _close_interface_default_generic_type(self, typ: None) -> None: ...

    @overload
    def _close_interface_default_generic_type(self, typ: HirType) -> HirType: ...

    def _close_interface_default_generic_type(
        self,
        typ: HirType | None,
    ) -> HirType | None:
        if typ is None:
            return None
        if isinstance(typ, HirUnresolvedType):
            cls = self._classes.get(typ.name)
            if cls is not None and cls.generic_params:
                defaults = [parameter.default for parameter in cls.generic_params]
                if all(default is not None for default in defaults):
                    return HirGenericClassType(
                        name=typ.name,
                        type_args=[
                            copy.deepcopy(default)
                            for default in defaults
                            if default is not None
                        ],
                    )
            return typ
        if isinstance(
            typ,
            (HirRefType, HirCrefType, HirVrefType, HirConstType, HirTypeObjectType),
        ):
            typ.inner = self._close_interface_default_generic_type(typ.inner)
            return typ
        if isinstance(typ, HirFuncType):
            typ.params = [
                self._close_interface_default_generic_type(parameter)
                for parameter in typ.params
            ]
            typ.return_type = self._close_interface_default_generic_type(
                typ.return_type,
            )
            return typ
        if isinstance(typ, (HirListType, HirIListType, HirSetType)):
            typ.inner = self._close_interface_default_generic_type(typ.inner)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._close_interface_default_generic_type(typ.key)
            typ.value = self._close_interface_default_generic_type(typ.value)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [
                self._close_interface_default_generic_type(element)
                for element in typ.elements
            ]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._close_interface_default_generic_type(typ.inner)
            return typ
        if isinstance(typ, (HirVariantType, HirUnionType)):
            typ.members = [
                self._close_interface_default_generic_type(member)
                for member in typ.members
            ]
            return typ
        if isinstance(typ, HirConstrainedProtocolType):
            typ.associated_types = {
                name: self._close_interface_default_generic_type(associated_type)
                for name, associated_type in typ.associated_types.items()
            }
            return typ
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [
                self._close_interface_default_generic_type(type_argument)
                for type_argument in typ.type_args
            ]
            return typ
        return typ

    def _interface_open_type_reason(self, typ: HirType | None) -> str | None:
        if typ is None:
            return None
        if isinstance(typ, HirUnionType):
            return "union constraints are not closed ABI types"
        if isinstance(typ, HirUnresolvedType):
            cls = self._classes.get(typ.name)
            if cls is not None and cls.generic_params:
                missing = [
                    parameter.name
                    for parameter in cls.generic_params
                    if parameter.default is None
                ]
                if missing:
                    return (
                        f"generic class {typ.name} requires type arguments for "
                        "closed ABI"
                    )
            protocol = self._protocols.get(typ.name)
            if protocol is not None and protocol.generic_params:
                missing = [
                    parameter.name
                    for parameter in protocol.generic_params
                    if parameter.default is None
                ]
                if missing:
                    return (
                        f"generic protocol {typ.name} requires type arguments "
                        "for closed ABI"
                    )
        if isinstance(
            typ,
            (HirRefType, HirCrefType, HirVrefType, HirConstType, HirTypeObjectType),
        ):
            return self._interface_open_type_reason(typ.inner)
        if isinstance(typ, HirFuncType):
            for parameter in typ.params:
                reason = self._interface_open_type_reason(parameter)
                if reason is not None:
                    return reason
                reason = self._interface_callable_class_boundary_reason(
                    parameter,
                    position="parameters",
                )
                if reason is not None:
                    return reason
            reason = self._interface_open_type_reason(typ.return_type)
            if reason is not None:
                return reason
            return self._interface_callable_class_boundary_reason(
                typ.return_type,
                position="return types",
            )
        if isinstance(typ, (HirListType, HirIListType, HirSetType)):
            return self._interface_open_type_reason(typ.inner)
        if isinstance(typ, HirDictType):
            return self._interface_open_type_reason(
                typ.key,
            ) or self._interface_open_type_reason(typ.value)
        if isinstance(typ, HirTupleType):
            for element in typ.elements:
                reason = self._interface_open_type_reason(element)
                if reason is not None:
                    return reason
            return None
        if isinstance(typ, HirArrayType):
            return self._interface_open_type_reason(typ.inner)
        if isinstance(typ, HirVariantType):
            for member in typ.members:
                reason = self._interface_open_type_reason(member)
                if reason is not None:
                    return reason
            return None
        if isinstance(typ, HirConstrainedProtocolType):
            for associated_type in typ.associated_types.values():
                reason = self._interface_open_type_reason(associated_type)
                if reason is not None:
                    return reason
            return None
        if isinstance(typ, HirGenericClassType):
            for type_argument in typ.type_args:
                reason = self._interface_open_type_reason(type_argument)
                if reason is not None:
                    return reason
        return None

    def _interface_callable_class_boundary_reason(
        self,
        typ: HirType | None,
        *,
        position: str,
    ) -> str | None:
        if typ is None:
            return None
        if isinstance(typ, HirUnresolvedType):
            if typ.name in self._classes:
                return (
                    f"callable by-value class {position} do not have a stable "
                    "closed interface ABI yet; use vref or variant"
                )
            return None
        if isinstance(typ, HirGenericClassType):
            return (
                f"callable by-value class {position} do not have a stable "
                "closed interface ABI yet; use vref or variant"
            )
        if isinstance(typ, (HirRefType, HirCrefType)):
            if (
                self._interface_callable_class_boundary_reason(
                    typ.inner,
                    position=position,
                )
                is not None
            ):
                return (
                    f"callable ref/cref class {position} do not have a stable "
                    "closed interface wrapper ABI yet; use vref or variant"
                )
            return None
        if isinstance(typ, HirConstType):
            return self._interface_callable_class_boundary_reason(
                typ.inner,
                position=position,
            )
        return None
