"""Vref wrapper codegen 的 interface_identity 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.type_identity import semantic_type_spelling

from cyc.codegen.vref_wrappers import (
    HirClass,
    HirFunction,
    class_linearization,
    decorators_mark_const_method,
    decorators_mark_staticmethod,
    is_vref_protocol_method_name,
)


class _VrefWrapperCodegenInterfaceIdentity:
    """封装 vref wrapper 的 interface_identity 能力。"""

    def _method_owner_name(self, method: HirFunction) -> str:
        protocol_owner = getattr(method, "_owner_protocol_name", None)
        if protocol_owner:
            return protocol_owner
        owner = getattr(method, "_owner_class_name", None)
        if owner:
            return owner
        for class_name, cls in getattr(self, "_hir_class_map", {}).items():
            if any(member is method for member in getattr(cls, "members", [])):
                return class_name
        if "__" in method.name:
            return method.name.split("__", 1)[0]
        raise TypeError(f"Cannot infer owner for method {method.name}")

    def _method_symbol_name(self, owner_name: str, method: HirFunction) -> str:
        origin_module = getattr(method, "_origin_module_name", None)
        has_origin_prefix = bool(origin_module and method.name.startswith(f"{origin_module}__"))
        if has_origin_prefix:
            base_name = method.name
        elif method.name.startswith(f"{owner_name}__"):
            base_name = method.name
        else:
            base_name = f"{owner_name}__{method.name}"
        if (
            origin_module
            and origin_module != getattr(self, "_module_name", None)
            and not base_name.startswith(f"{origin_module}__")
        ):
            external_name = f"{origin_module}__{base_name}"
            if self._func_cache.get(external_name) is not None:
                return external_name
            if self._func_cache.get(base_name) is not None:
                return base_name
            return external_name
        return base_name

    def _vref_method_index(self, method: HirFunction, target_type=None) -> int:
        target_name = self._type_name(target_type)
        owner_name = target_name or self._method_owner_name(method)
        methods = self._vref_protocol_interface_methods(owner_name)
        for idx, candidate in enumerate(methods):
            if candidate is method:
                return idx
        method_key = self._vref_interface_slot_key(method)
        for idx, candidate in enumerate(methods):
            if self._vref_interface_slot_key(candidate) == method_key:
                return idx
        raise TypeError(f"Method {method.source_name or method.name} is not in vref interface {owner_name}")

    def _vref_interface_slot_key(self, method: HirFunction) -> tuple:
        value_params = self._method_value_params(method)
        return (
            method.source_name or method.name,
            self._vref_receiver_key(method),
            tuple(self._vref_type_key(self._vref_param_declared_type(param)) for param in value_params),
            self._vref_type_key(method.return_type),
        )

    def _vref_symbol_slot_key(self, method: HirFunction) -> tuple | None:
        owner_name = self._method_owner_name(method)
        source_name = method.source_name or method.name
        matching_slots = [
            candidate
            for candidate in self._vref_protocol_interface_methods(owner_name)
            if (candidate.source_name or candidate.name) == source_name
        ]
        if len(matching_slots) <= 1:
            return None
        return self._vref_interface_slot_key(method)

    def _vref_receiver_key(self, method: HirFunction) -> str:
        if decorators_mark_staticmethod(getattr(method, "decorator_calls", [])):
            return "static"
        if decorators_mark_const_method(getattr(method, "decorator_calls", [])):
            return "cref"
        return "ref"

    def _vref_type_key(self, typ) -> str:
        if typ is None:
            return "None"
        return semantic_type_spelling(self._normalize_type_for_key(typ))

    def _vref_interface_methods(self, cls: HirClass | None) -> list[HirFunction]:
        if cls is None:
            return []
        methods: list[HirFunction] = []
        index_by_key: dict[tuple, int] = {}
        for current in reversed(self._class_chain(cls)):
            if current.scope is not None:
                for overloads in current.scope.overloads.values():
                    for member in overloads.funcs:
                        if self._is_vref_interface_method(member):
                            key = self._vref_interface_slot_key(member)
                            if key in index_by_key:
                                methods[index_by_key[key]] = member
                            else:
                                index_by_key[key] = len(methods)
                                methods.append(member)
            else:
                for member in current.members:
                    if isinstance(member, HirFunction) and self._is_vref_interface_method(member):
                        key = self._vref_interface_slot_key(member)
                        if key in index_by_key:
                            methods[index_by_key[key]] = member
                        else:
                            index_by_key[key] = len(methods)
                            methods.append(member)
        return methods

    def _is_vref_interface_method(self, member: HirFunction) -> bool:
        name = member.source_name or member.name
        if name in {"__init__", "__del__"}:
            return False
        if decorators_mark_staticmethod(getattr(member, "decorator_calls", [])):
            return False
        return bool(getattr(member, "is_interface_abi", False) or is_vref_protocol_method_name(name))

    def _vref_protocol_interface_methods(self, protocol_name: str) -> list[HirFunction]:
        protocol = self._protocol_for_vref_key(protocol_name)
        if protocol is not None:
            methods_by_key = getattr(protocol, "_vref_interface_methods_by_key", {})
            if protocol_name in methods_by_key:
                return list(methods_by_key[protocol_name])
            return list(getattr(protocol, "_vref_interface_methods", []))
        cls = self._class_for_vref_key(protocol_name)
        if cls is not None:
            methods_by_key = getattr(cls, "_vref_interface_methods_by_key", {})
            if protocol_name in methods_by_key:
                return list(methods_by_key[protocol_name])
            return self._vref_interface_methods(cls)
        return []

    def _class_chain(self, cls: HirClass | None) -> list[HirClass]:
        if cls is None:
            return []
        return list(reversed(class_linearization(cls, self._hir_class_map)))
