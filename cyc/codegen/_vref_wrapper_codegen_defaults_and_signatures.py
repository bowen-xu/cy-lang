"""Vref wrapper codegen 的 defaults_and_signatures 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.vref_wrappers import (
    HirFuncType,
    HirFunction,
    clean_callable_storage_abi_for_type,
    protocol_default_function,
    vref_unimplemented_symbol,
)


class _VrefWrapperCodegenDefaultsAndSignatures:
    """封装 vref wrapper 的 defaults_and_signatures 能力。"""

    def _vref_unimplemented_stub(self, actual_name: str, interface_method: HirFunction):
        owner = self._method_owner_name(interface_method)
        source = interface_method.source_name or interface_method.name
        name = vref_unimplemented_symbol(
            actual_name=actual_name,
            owner_name=owner,
            source_name=source,
            method_name=interface_method.name,
            clean=True,
            slot_key=self._vref_symbol_slot_key(interface_method),
        )
        existing = self._func_cache.get(name)
        if existing is not None:
            return self._bitcast_value(existing, self._ptr_to(self._int8))

        fn_type = self._vref_clean_wrapper_function_type(interface_method)
        stub = self._create_function_from_type(name, fn_type)
        self._set_linkage(stub, "internal")
        self._func_cache[name] = stub

        saved_builder = self._builder
        block = self._append_basic_block(stub, "entry")
        self._builder = self._ir_builder_at(block)
        panic = self._get_global("cy_panic_null_ref")
        self._call(panic, [])
        self._unreachable()
        self._builder = saved_builder
        return self._bitcast_value(stub, self._ptr_to(self._int8))

    def _protocol_default_for_interface_method(self, interface_method: HirFunction) -> HirFunction | None:
        protocol_name = (
            getattr(interface_method, "_owner_protocol_base_name", None)
            or getattr(interface_method, "_owner_protocol_name", None)
        )
        protocol = getattr(self, "_hir_protocol_map", {}).get(protocol_name)
        if protocol is None:
            return None
        source = interface_method.source_name or interface_method.name
        for method in getattr(protocol, "_all_methods", protocol.methods):
            if method.name == source:
                return protocol_default_function(protocol, method)
        return None

    def _protocol_default_self_value(self, default_method: HirFunction, actual_name: str, obj):
        target_name = (
            getattr(default_method, "_owner_protocol_base_name", None)
            or self._method_owner_name(default_method)
        )
        vtable = self._vtable_pointer(target_name, actual_name)
        value = self._null(self._vref_type)
        value = self._insert_value(value, obj, 0, name="protocol_default_self_obj")
        return self._insert_value(value, vtable, 1, name="protocol_default_self")

    def _vref_clean_wrapper_function_type(self, method: HirFunction):
        if method.return_type is None:
            ret_type = self._void
        else:
            ret_type = self._llvm_clean_signature_type(method.return_type)
        params = [self._ptr_to(self._int8)]
        for index, param in enumerate(method.params[1:], start=1):
            params.append(self._vref_wrapper_param_type(
                method,
                self._vref_param_declared_type(param),
                clean=True,
                param_index=index,
            ))
        return self._fn_type(ret_type, params)

    def _vref_wrapper_param_type(
        self,
        method: HirFunction,
        param_type,
        *,
        clean: bool,
        param_index: int,
    ):
        if (
            clean
            and isinstance(param_type, HirFuncType)
            and param_index in (getattr(method, "_vref_clean_callable_param_indices", None) or set())
        ):
            return self._llvm_clean_callable_type(param_type)
        if clean:
            storage_abi = clean_callable_storage_abi_for_type(param_type)
            if storage_abi is not None:
                return self._llvm_type_for_callable_storage_abi(param_type, storage_abi)
        return self._llvm_type(param_type)

    def _vref_wrapper_value_param_count(self, method: HirFunction) -> int:
        return max(len(method.params) - 1, 0) if method.params and method.params[0].name == "self" else len(method.params)
