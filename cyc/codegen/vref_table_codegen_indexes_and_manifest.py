"""Emit vref/type-object descriptor indexes and the module manifest."""

from __future__ import annotations

from collections.abc import Sequence

from cyc.codegen.vref_table_codegen_contracts import VrefTableIRValueLike
from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.vref_abi import (
    INTERFACE_ABI_MANIFEST_COUNT_SYMBOL,
    INTERFACE_ABI_MANIFEST_INDEX_SYMBOL,
    INTERFACE_ABI_MODULE_MANIFEST_VERSION,
    abi_identity_hash,
    module_interface_abi_manifest_count_symbol,
    module_interface_abi_manifest_index_symbol,
    module_interface_abi_manifest_symbol,
    module_type_object_constructor_table_index_symbol,
    module_type_object_static_witness_table_index_symbol,
    module_vref_witness_descriptor_index_symbol,
)

__all__: list[str] = ["VrefTableCodegenIndexesAndManifestMixin"]


class VrefTableCodegenIndexesAndManifestMixin:
    """Emit descriptor indexes and the interface ABI module manifest."""

    def _emit_type_object_result_layout_index(
        self: VrefTableCodegenHost,
        *,
        descriptors: dict[str, VrefTableIRValueLike],
        index_symbol: str,
        count_symbol: str,
        linkage: str,
    ) -> None:
        """Emit the ordered index of result-layout descriptors."""

        descriptor_values = [descriptors[name] for name in sorted(descriptors)]
        if not descriptor_values:
            return
        descriptor_ptr_type = self._ptr_to(
            self._type_object_result_layout_descriptor_type
        )
        self._emit_descriptor_index_globals(
            descriptors=descriptor_values,
            descriptor_ptr_type=descriptor_ptr_type,
            index_symbol=index_symbol,
            count_symbol=count_symbol,
            linkage=linkage,
        )

    def _emit_descriptor_index_globals(
        self: VrefTableCodegenHost,
        *,
        descriptors: Sequence[VrefTableIRValueLike],
        descriptor_ptr_type: object,
        index_symbol: str,
        count_symbol: str,
        linkage: str,
    ) -> None:
        """Emit the descriptor pointer array and its corresponding count global."""

        if self._find_global(index_symbol) is not None:
            return
        array_type = self._array_type(descriptor_ptr_type, len(descriptors))
        index = self._global_variable(index_symbol, array_type)
        if linkage != "external":
            self._set_linkage(index, linkage)
        self._set_global_constant(index, True)
        self._set_initializer(index, self._const(array_type, descriptors))

        count = self._global_variable(count_symbol, self._int64)
        if linkage != "external":
            self._set_linkage(count, linkage)
        self._set_global_constant(count, True)
        self._set_initializer(count, self._const_i64(len(descriptors)))

    def _emit_interface_abi_module_manifest(self: VrefTableCodegenHost) -> None:
        """Emit the interface ABI manifest for the current module."""

        module_name = self._module_name or "module"
        symbol = module_interface_abi_manifest_symbol(module_name)
        if self._find_global(symbol) is not None:
            return

        vref_count = len(self._vref_witness_descriptors)
        static_count = len(self._type_object_static_witness_table_descriptors)
        ctor_count = len(self._type_object_constructor_table_descriptors)

        manifest = self._global_variable(
            symbol, self._interface_abi_module_manifest_type
        )
        self._set_global_constant(manifest, True)
        self._set_initializer(
            manifest,
            self._const(
                self._interface_abi_module_manifest_type,
                [
                    self._const_i64(INTERFACE_ABI_MODULE_MANIFEST_VERSION),
                    self._const_i64(abi_identity_hash(module_name)),
                    self._const_i64(vref_count),
                    self._global_as_i8_ptr(
                        module_vref_witness_descriptor_index_symbol(module_name)
                    ),
                    self._const_i64(static_count),
                    self._global_as_i8_ptr(
                        module_type_object_static_witness_table_index_symbol(
                            module_name
                        )
                    ),
                    self._const_i64(ctor_count),
                    self._global_as_i8_ptr(
                        module_type_object_constructor_table_index_symbol(module_name)
                    ),
                ],
            ),
        )
        self._emit_interface_abi_manifest_index(manifest)

    def _emit_interface_abi_manifest_index(
        self: VrefTableCodegenHost,
        manifest: VrefTableIRValueLike,
    ) -> None:
        """Emit internal and external indexes for the module manifest."""

        manifest_ptr_type = self._ptr_to(self._interface_abi_module_manifest_type)
        self._emit_descriptor_index_globals(
            descriptors=[manifest],
            descriptor_ptr_type=manifest_ptr_type,
            index_symbol=INTERFACE_ABI_MANIFEST_INDEX_SYMBOL,
            count_symbol=INTERFACE_ABI_MANIFEST_COUNT_SYMBOL,
            linkage="internal",
        )
        self._emit_descriptor_index_globals(
            descriptors=[manifest],
            descriptor_ptr_type=manifest_ptr_type,
            index_symbol=module_interface_abi_manifest_index_symbol(
                self._module_name or "module"
            ),
            count_symbol=module_interface_abi_manifest_count_symbol(
                self._module_name or "module"
            ),
            linkage="external",
        )

    def _global_as_i8_ptr(
        self: VrefTableCodegenHost, symbol: str
    ) -> VrefTableIRValueLike:
        """Cast an emitted global to an erased pointer, or return null if absent."""

        global_value = self._find_global(symbol)
        if not self._is_global_variable_value(global_value):
            return self._null(self._ptr_to(self._int8))
        return self._bitcast_value(global_value, self._ptr_to(self._int8))

    def _erased_function_global(
        self: VrefTableCodegenHost,
        function_name: str,
    ) -> VrefTableIRValueLike:
        """Return the erased pointer of a declared function."""

        fn = self._func_cache.get(function_name)
        if fn is None:
            raise TypeError(
                f"Missing function for type-object witness table: {function_name}"
            )
        return self._bitcast_value(fn, self._ptr_to(self._int8))
