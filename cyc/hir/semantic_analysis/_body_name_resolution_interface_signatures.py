"""Body name resolution 的 interface_signatures 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.name_resolution_bodies import (
    HirArrayType,
    HirConstType,
    HirConstrainedProtocolType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirFunction,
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
    copy,
    decorators_mark_staticmethod,
)


class _BodyNameResolutionInterfaceSignatures:
    """封装 body 名称解析的 interface_signatures 阶段。"""

    def _validate_interface_function_signature(self, func: HirFunction, *, context: str) -> None:
        source_name = func.source_name or func.name
        if context not in {"module function", "class method"}:
            raise self._name_error(f"@interface decorator is not supported on {context} {source_name}")
        if context == "module function" and getattr(func, "is_ellipsis_body", False):
            raise self._name_error(f"Interface function {source_name} is signature-only and has no implementation")
        if context == "class method" and source_name in {"__init__", "__del__"}:
            raise self._name_error(f"@interface cannot decorate lifecycle method {source_name}")
        if (
            context == "class method"
            and not decorators_mark_staticmethod(getattr(func, "decorator_calls", []))
            and (not func.params or func.params[0].name != "self")
        ):
            raise self._name_error(f"Interface method {source_name} must declare self or be marked @staticmethod")
        if func.generic_params:
            raise self._name_error(f"@interface cannot decorate generic function {source_name}")
        skip_self = (
            context == "class method"
            and not decorators_mark_staticmethod(getattr(func, "decorator_calls", []))
            and bool(func.params)
            and func.params[0].name == "self"
        )
        value_params = func.params[1:] if skip_self else func.params
        label = "Interface method" if context == "class method" else "Interface function"
        closed_member_text = "vtable/static interface members" if context == "class method" else "interface ABI functions"
        for param in value_params:
            if param.is_args or param.is_kwargs:
                raise self._name_error(
                    f"{label} {source_name} cannot use *args or **kwargs; "
                    f"{closed_member_text} require closed ABI signatures"
                )
            if param.type_annotation is None:
                raise self._name_error(
                    f"{label} {source_name} has open parameter {param.name}; "
                    f"{closed_member_text} require closed ABI signatures"
                )
            param.type_annotation = self._close_interface_default_generic_type(param.type_annotation)
            reason = self._interface_open_type_reason(param.type_annotation)
            if reason is not None:
                raise self._name_error(
                    f"{label} {source_name} has open parameter {param.name}: {reason}; "
                    f"{closed_member_text} require closed ABI signatures"
                )
        if func.return_type is None:
            raise self._name_error(
                f"{label} {source_name} has open return type; "
                f"{closed_member_text} require explicit closed return annotations"
            )
        func.return_type = self._close_interface_default_generic_type(func.return_type)
        reason = self._interface_open_type_reason(func.return_type)
        if reason is not None:
            raise self._name_error(
                f"{label} {source_name} has open return type: {reason}; "
                f"{closed_member_text} require closed ABI signatures"
            )

    def _close_interface_default_generic_type(self, typ: HirType | None) -> HirType | None:
        if typ is None:
            return None
        if isinstance(typ, HirUnresolvedType):
            cls = getattr(self, "_classes", {}).get(typ.name)
            if cls is not None and getattr(cls, "generic_params", None):
                if all(getattr(param, "default", None) is not None for param in cls.generic_params):
                    return HirGenericClassType(
                        name=typ.name,
                        type_args=[copy.deepcopy(param.default) for param in cls.generic_params],
                    )
            return typ
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType, HirConstType, HirTypeObjectType)):
            typ.inner = self._close_interface_default_generic_type(typ.inner)
            return typ
        if isinstance(typ, HirFuncType):
            typ.params = [self._close_interface_default_generic_type(param) for param in typ.params]
            typ.return_type = self._close_interface_default_generic_type(typ.return_type)
            return typ
        if isinstance(typ, (HirListType, HirIListType, HirSetType)):
            typ.inner = self._close_interface_default_generic_type(typ.inner)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._close_interface_default_generic_type(typ.key)
            typ.value = self._close_interface_default_generic_type(typ.value)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [self._close_interface_default_generic_type(element) for element in typ.elements]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._close_interface_default_generic_type(typ.inner)
            return typ
        if isinstance(typ, (HirVariantType, HirUnionType)):
            typ.members = [self._close_interface_default_generic_type(member) for member in typ.members]
            return typ
        if isinstance(typ, HirConstrainedProtocolType):
            typ.associated_types = {
                name: self._close_interface_default_generic_type(associated_type)
                for name, associated_type in typ.associated_types.items()
            }
            return typ
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [self._close_interface_default_generic_type(type_arg) for type_arg in typ.type_args]
            return typ
        return typ

    def _interface_open_type_reason(self, typ: HirType | None) -> str | None:
        if typ is None:
            return None
        if isinstance(typ, HirUnionType):
            return "union constraints are not closed ABI types"
        if isinstance(typ, HirUnresolvedType):
            cls = getattr(self, "_classes", {}).get(typ.name)
            if cls is not None and getattr(cls, "generic_params", None):
                missing = [
                    param.name
                    for param in cls.generic_params
                    if getattr(param, "default", None) is None
                ]
                if missing:
                    return f"generic class {typ.name} requires type arguments for closed ABI"
            protocol = getattr(self, "_protocols", {}).get(typ.name)
            if protocol is not None and getattr(protocol, "generic_params", None):
                missing = [
                    param.name
                    for param in protocol.generic_params
                    if getattr(param, "default", None) is None
                ]
                if missing:
                    return f"generic protocol {typ.name} requires type arguments for closed ABI"
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType, HirConstType, HirTypeObjectType)):
            return self._interface_open_type_reason(typ.inner)
        if isinstance(typ, HirFuncType):
            for param in typ.params:
                reason = self._interface_open_type_reason(param)
                if reason is not None:
                    return reason
                reason = self._interface_callable_class_boundary_unsupported_reason(param, position="parameters")
                if reason is not None:
                    return reason
            reason = self._interface_open_type_reason(typ.return_type)
            if reason is not None:
                return reason
            reason = self._interface_callable_class_boundary_unsupported_reason(typ.return_type, position="return types")
            if reason is not None:
                return reason
            return None
        if isinstance(typ, (HirListType, HirIListType, HirSetType)):
            return self._interface_open_type_reason(typ.inner)
        if isinstance(typ, HirDictType):
            return self._interface_open_type_reason(typ.key) or self._interface_open_type_reason(typ.value)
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
            for type_arg in typ.type_args:
                reason = self._interface_open_type_reason(type_arg)
                if reason is not None:
                    return reason
            return None
        return None

    def _interface_callable_class_boundary_unsupported_reason(self, typ: HirType | None, *, position: str) -> str | None:
        if typ is None:
            return None
        if isinstance(typ, HirUnresolvedType):
            if typ.name in getattr(self, "_classes", {}):
                return f"callable by-value class {position} do not have a stable closed interface ABI yet; use vref or variant"
            return None
        if isinstance(typ, HirGenericClassType):
            return f"callable by-value class {position} do not have a stable closed interface ABI yet; use vref or variant"
        if isinstance(typ, (HirRefType, HirCrefType)):
            if self._interface_callable_class_boundary_unsupported_reason(typ.inner, position=position) is not None:
                return f"callable ref/cref class {position} do not have a stable closed interface wrapper ABI yet; use vref or variant"
            return None
        if isinstance(typ, HirConstType):
            return self._interface_callable_class_boundary_unsupported_reason(typ.inner, position=position)
        return None
