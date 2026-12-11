"""Resolve the owner, slot, and ABI symbol identity of a vref interface method."""

from __future__ import annotations

from cyc.codegen.vref_wrapper_codegen_contracts import VrefInterfaceSlotKey
from cyc.codegen.vref_wrapper_codegen_host import VrefWrapperCodegenHost
from cyc.hir.class_layout import class_linearization
from cyc.hir.decorators import (
    decorators_mark_const_method,
    decorators_mark_staticmethod,
)
from cyc.hir.nodes import HirClass, HirFunction, HirType
from cyc.hir.symbol_identity import function_abi_symbol_name, function_owner_symbol_name
from cyc.hir.type_identity import semantic_type_spelling
from cyc.vref_abi import is_vref_protocol_method_name

__all__: list[str] = ["VrefWrapperCodegenInterfaceIdentityMixin"]


class VrefWrapperCodegenInterfaceIdentityMixin:
    """Resolve the stable owner, slot, and symbol identity of a vref interface method."""

    def _method_owner_name(self: VrefWrapperCodegenHost, method: HirFunction) -> str:
        """Return the owner name used by a method in the vref ABI."""

        protocol_owner = method.owner_protocol_name
        if protocol_owner:
            return protocol_owner
        owner = method.symbol_identity.owner_name
        if owner:
            return owner
        for class_name, cls in self._hir_class_map.items():
            if any(member is method for member in cls.members):
                return class_name
        raise TypeError(f"Cannot infer owner for method {method.name}")

    def _method_symbol_name(
        self: VrefWrapperCodegenHost, owner_name: str, method: HirFunction
    ) -> str:
        """Return the ABI symbol a method should call in the current module."""

        origin_module = method.provenance.origin_module_name
        base_name = function_owner_symbol_name(
            method,
            fallback_owner_name=owner_name,
        )
        external_name = function_abi_symbol_name(
            method,
            fallback_owner_name=owner_name,
            origin_module=origin_module,
            current_module=self._module_name,
            externalize_imported=True,
        )
        if external_name == base_name:
            return base_name
        if self._func_cache.get(external_name) is not None:
            return external_name
        if self._func_cache.get(base_name) is not None:
            return base_name
        return external_name

    def _vref_method_index(
        self: VrefWrapperCodegenHost,
        method: HirFunction,
        target_type: HirType | None = None,
    ) -> int:
        """Return the stable slot index of a method in the target witness table."""

        target_name = self._type_name(target_type)
        owner_name = target_name or self._method_owner_name(method)
        methods = self._vref_protocol_interface_methods(owner_name)
        for index, candidate in enumerate(methods):
            if candidate is method:
                return index
        method_key = self._vref_interface_slot_key(method)
        for index, candidate in enumerate(methods):
            if self._vref_interface_slot_key(candidate) == method_key:
                return index
        source_name = method.source_name or method.name
        raise TypeError(f"Method {source_name} is not in vref interface {owner_name}")

    def _vref_interface_slot_key(
        self: VrefWrapperCodegenHost,
        method: HirFunction,
    ) -> VrefInterfaceSlotKey:
        """Build an overload-safe vref interface slot key."""

        value_params = self._method_value_params(method)
        return (
            method.source_name or method.name,
            self._vref_receiver_key(method),
            tuple(
                self._vref_type_key(self._vref_param_declared_type(parameter))
                for parameter in value_params
            ),
            self._vref_type_key(method.return_type),
        )

    def _vref_symbol_slot_key(
        self: VrefWrapperCodegenHost,
        method: HirFunction,
    ) -> VrefInterfaceSlotKey | None:
        """Return a symbol-disambiguated slot key only when same-name overloads exist."""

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

    def _vref_receiver_key(self: VrefWrapperCodegenHost, method: HirFunction) -> str:
        """Return the receiver ABI category of an interface slot."""

        if decorators_mark_staticmethod(method.decorator_calls):
            return "static"
        if decorators_mark_const_method(method.decorator_calls):
            return "cref"
        return "ref"

    def _vref_type_key(self: VrefWrapperCodegenHost, hir_type: HirType | None) -> str:
        """Return the semantic type key used by an interface slot."""

        if hir_type is None:
            return "None"
        return semantic_type_spelling(self._normalize_type_for_key(hir_type))

    def _vref_interface_methods(
        self: VrefWrapperCodegenHost, cls: HirClass | None
    ) -> list[HirFunction]:
        """Collect and override class vref interface methods in inheritance order."""

        if cls is None:
            return []
        methods: list[HirFunction] = []
        index_by_key: dict[VrefInterfaceSlotKey, int] = {}
        for current in reversed(self._class_chain(cls)):
            if current.scope is not None:
                candidates = (
                    member
                    for overloads in current.scope.overloads.values()
                    for member in overloads.funcs
                )
            else:
                candidates = (
                    member
                    for member in current.members
                    if isinstance(member, HirFunction)
                )
            for member in candidates:
                if not self._is_vref_interface_method(member):
                    continue
                key = self._vref_interface_slot_key(member)
                if key in index_by_key:
                    methods[index_by_key[key]] = member
                else:
                    index_by_key[key] = len(methods)
                    methods.append(member)
        return methods

    def _is_vref_interface_method(
        self: VrefWrapperCodegenHost, member: HirFunction
    ) -> bool:
        """Determine whether a function occupies a vref witness slot."""

        name = member.source_name or member.name
        if name in {"__init__", "__del__"}:
            return False
        if decorators_mark_staticmethod(member.decorator_calls):
            return False
        return member.is_interface_abi or is_vref_protocol_method_name(name)

    def _vref_protocol_interface_methods(
        self: VrefWrapperCodegenHost,
        protocol_name: str,
    ) -> list[HirFunction]:
        """Return the witness methods corresponding to a protocol or class-interface key."""

        protocol = self._protocol_for_vref_key(protocol_name)
        if protocol is not None:
            methods_by_key = protocol.vref_interface_methods_by_key
            if protocol_name in methods_by_key:
                return list(methods_by_key[protocol_name])
            return list(protocol.vref_interface_methods)
        cls = self._class_for_vref_key(protocol_name)
        if cls is not None:
            methods_by_key = cls.vref_interface_methods_by_key
            if protocol_name in methods_by_key:
                return list(methods_by_key[protocol_name])
            return self._vref_interface_methods(cls)
        return []

    def _class_chain(
        self: VrefWrapperCodegenHost, cls: HirClass | None
    ) -> list[HirClass]:
        """Return a class linearization consistent with the legacy wrapper slot order."""

        if cls is None:
            return []
        return list(reversed(class_linearization(cls, self._hir_class_map)))
