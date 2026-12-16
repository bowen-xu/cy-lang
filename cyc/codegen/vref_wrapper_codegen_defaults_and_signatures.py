"""Emit vref wrapper clean signatures, default implementations, and missing-implementation stubs."""

from __future__ import annotations

from cyc.codegen.vref_wrapper_codegen_contracts import (
    VrefIRValueLike,
    vref_unimplemented_symbol,
)
from cyc.codegen.vref_wrapper_codegen_host import VrefWrapperCodegenHost
from cyc.hir.nodes import HirFunction, HirFuncType, HirType
from cyc.hir.protocol_defaults import protocol_default_function
from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type

__all__: list[str] = ["VrefWrapperCodegenDefaultsAndSignaturesMixin"]


class VrefWrapperCodegenDefaultsAndSignaturesMixin:
    """Implement clean wrapper signatures, protocol default implementations, and unimplemented stubs."""

    _builder: object  # pyright: ignore[reportUninitializedInstanceVariable]  # Initialized by the composition root host

    def _vref_unimplemented_stub(
        self: VrefWrapperCodegenHost,
        actual_name: str,
        interface_method: HirFunction,
    ) -> VrefIRValueLike:
        """Emit a missing witness stub that invokes null-ref panic."""

        owner = self._method_owner_name(interface_method)
        source_name = interface_method.source_name or interface_method.name
        name = vref_unimplemented_symbol(
            actual_name=actual_name,
            owner_name=owner,
            source_name=source_name,
            method_name=interface_method.name,
            clean=True,
            slot_key=self._vref_symbol_slot_key(interface_method),
        )
        existing = self._func_cache.get(name)
        if existing is not None:
            return self._bitcast_value(existing, self._ptr_to(self._int8))

        function_type = self._vref_clean_wrapper_function_type(interface_method)
        stub = self._create_function_from_type(name, function_type)
        self._set_linkage(stub, "internal")
        self._func_cache[name] = stub

        saved_builder = self._builder
        block = self._append_basic_block(stub, "entry")
        self._builder = self._ir_builder_at(block)
        panic = self._get_global("cy_panic_null_ref")
        _ = self._call(panic, [])
        _ = self._unreachable()
        self._builder = saved_builder
        return self._bitcast_value(stub, self._ptr_to(self._int8))

    def _protocol_default_for_interface_method(
        self: VrefWrapperCodegenHost,
        interface_method: HirFunction,
    ) -> HirFunction | None:
        """Return the resolved protocol default function corresponding to an interface method."""

        protocol_name = (
            interface_method.owner_protocol_base_name
            or interface_method.owner_protocol_name
        )
        if protocol_name is None:
            return None
        protocol = self._hir_protocol_map.get(protocol_name)
        if protocol is None:
            return None
        source_name = interface_method.source_name or interface_method.name
        for method in protocol.all_methods or protocol.methods:
            if method.name == source_name:
                return protocol_default_function(protocol, method)
        return None

    def _protocol_default_self_value(
        self: VrefWrapperCodegenHost,
        default_method: HirFunction,
        actual_name: str,
        object_pointer: VrefIRValueLike,
    ) -> VrefIRValueLike:
        """Build the vref self aggregate received by a protocol default method."""

        target_name = (
            default_method.owner_protocol_base_name
            or self._method_owner_name(default_method)
        )
        vtable = self._vtable_pointer(target_name, actual_name)
        value = self._null(self._vref_type)
        value = self._insert_value(
            value,
            object_pointer,
            0,
            name="protocol_default_self_obj",
        )
        return self._insert_value(
            value,
            vtable,
            1,
            name="protocol_default_self",
        )

    def _vref_clean_wrapper_function_type(
        self: VrefWrapperCodegenHost, method: HirFunction
    ) -> object:
        """Build the exact function type for a witness table clean slot."""

        return_type = (
            self._void
            if method.return_type is None
            else self._llvm_clean_signature_type(method.return_type)
        )
        parameter_types: list[object] = [self._ptr_to(self._int8)]
        for index, parameter in enumerate(method.params[1:], start=1):
            parameter_types.append(
                self._vref_wrapper_param_type(
                    method,
                    self._vref_param_declared_type(parameter),
                    clean=True,
                    param_index=index,
                )
            )
        return self._fn_type(return_type, parameter_types)

    def _vref_wrapper_param_type(
        self: VrefWrapperCodegenHost,
        method: HirFunction,
        parameter_type: HirType | None,
        *,
        clean: bool,
        param_index: int,
    ) -> object:
        """Return the LLVM type of a wrapper parameter in the target clean ABI."""

        clean_indices = self._callable_abi_metadata.vref_clean_callable_param_indices
        if (
            clean
            and isinstance(parameter_type, HirFuncType)
            and param_index in clean_indices.get(id(method), frozenset())
        ):
            return self._llvm_clean_callable_type(parameter_type)
        if clean:
            storage_abi = clean_callable_storage_abi_for_type(
                parameter_type,
                classes=self._hir_class_map,
            )
            if storage_abi is not None and parameter_type is not None:
                return self._llvm_type_for_callable_storage_abi(
                    parameter_type,
                    storage_abi,
                )
        return self._llvm_type(parameter_type)

    def _vref_wrapper_value_param_count(
        self: VrefWrapperCodegenHost, method: HirFunction
    ) -> int:
        """Return the number of value parameters excluding self in the wrapper signature."""

        if method.params and method.params[0].name == "self":
            return len(method.params) - 1
        return len(method.params)
