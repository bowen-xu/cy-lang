"""Session-owned property facade for LLVM code generation collaborators."""

from __future__ import annotations

from cyc.codegen.codegen_state import CodegenModuleState
from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.declaration_context import CodegenDeclarationContext
from cyc.hir.nodes import HirClass, HirProtocol
from cyc.mir.callable_storage_abi import CallableStorageAbiResolver
from cyc.mir.ir import MirFunction
from cyc.mir.module_abi import MirCallableAbiMetadata

__all__: list[str] = ["CodegenSessionFacade"]


class CodegenSessionFacade:
    """Expose session-owned codegen state without duplicating storage in mixins."""

    @property
    def _module_state(self) -> CodegenModuleState:
        """Return the module state supplied by the composition root."""

        raise NotImplementedError

    @_module_state.setter
    def _module_state(self, value: CodegenModuleState) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _declaration_context(self) -> CodegenDeclarationContext:
        """Return the HIR declaration context supplied by the root."""

        raise NotImplementedError

    @_declaration_context.setter
    def _declaration_context(self, value: CodegenDeclarationContext) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _var_cache(self) -> dict[str, object]:
        return self._module_state.var_cache

    @_var_cache.setter
    def _var_cache(self, value: dict[str, object]) -> None:
        self._module_state.var_cache = value

    @property
    def _mir_var_cache(self) -> dict[int, object]:
        return self._module_state.mir_var_cache

    @_mir_var_cache.setter
    def _mir_var_cache(self, value: dict[int, object]) -> None:
        self._module_state.mir_var_cache = value

    @property
    def _block_cache(self) -> dict[str, object]:
        return self._module_state.block_cache

    @_block_cache.setter
    def _block_cache(self, value: dict[str, object]) -> None:
        self._module_state.block_cache = value

    @property
    def _func_cache(self) -> dict[str, object]:
        return self._module_state.func_cache

    @_func_cache.setter
    def _func_cache(self, value: dict[str, object]) -> None:
        self._module_state.func_cache = value

    @property
    def _mir_function_cache(self) -> dict[str, MirFunction]:
        return self._module_state.mir_function_cache

    @_mir_function_cache.setter
    def _mir_function_cache(self, value: dict[str, MirFunction]) -> None:
        self._module_state.mir_function_cache = value

    @property
    def _global_var_cache(self) -> dict[str, object]:
        return self._module_state.global_var_cache

    @_global_var_cache.setter
    def _global_var_cache(self, value: dict[str, object]) -> None:
        self._module_state.global_var_cache = value

    @property
    def _extra_personality_functions(self) -> dict[str, str]:
        return self._module_state.extra_personality_functions

    @_extra_personality_functions.setter
    def _extra_personality_functions(self, value: dict[str, str]) -> None:
        self._module_state.extra_personality_functions = value

    @property
    def _cleanup_active_unwind(self) -> bool:
        return self._module_state.cleanup_active_unwind

    @_cleanup_active_unwind.setter
    def _cleanup_active_unwind(self, value: bool) -> None:
        self._module_state.cleanup_active_unwind = value

    def _replace_cleanup_active_unwind(self, value: bool) -> bool:
        """Replace the cleanup emission mode and return the previous value for scoped switching."""

        previous = self._module_state.cleanup_active_unwind
        self._module_state.cleanup_active_unwind = value
        return previous

    @property
    def _cleanup_terminate_blocks(self) -> dict[str, object]:
        return self._module_state.cleanup_terminate_blocks

    @_cleanup_terminate_blocks.setter
    def _cleanup_terminate_blocks(self, value: dict[str, object]) -> None:
        self._module_state.cleanup_terminate_blocks = value

    @property
    def _class_types(self) -> dict[str, object]:
        return self._module_state.class_types

    @_class_types.setter
    def _class_types(self, value: dict[str, object]) -> None:
        self._module_state.class_types = value

    @property
    def _callable_abi_metadata(self) -> MirCallableAbiMetadata:
        return self._module_state.callable_abi_metadata

    @_callable_abi_metadata.setter
    def _callable_abi_metadata(self, value: MirCallableAbiMetadata) -> None:
        self._module_state.callable_abi_metadata = value

    @property
    def _vref_witness_descriptors(self) -> dict[str, object]:
        return self._module_state.vref_witness_descriptors

    @_vref_witness_descriptors.setter
    def _vref_witness_descriptors(self, value: dict[str, object]) -> None:
        self._module_state.vref_witness_descriptors = value

    @property
    def _vref_witness_lookup_entries(self) -> dict[tuple[int, int], object]:
        return self._module_state.vref_witness_lookup_entries

    @_vref_witness_lookup_entries.setter
    def _vref_witness_lookup_entries(
        self, value: dict[tuple[int, int], object]
    ) -> None:
        self._module_state.vref_witness_lookup_entries = value

    @property
    def _type_object_static_witness_table_descriptors(self) -> dict[str, object]:
        return self._module_state.type_object_static_witness_table_descriptors

    @_type_object_static_witness_table_descriptors.setter
    def _type_object_static_witness_table_descriptors(
        self, value: dict[str, object]
    ) -> None:
        self._module_state.type_object_static_witness_table_descriptors = value

    @property
    def _type_object_constructor_table_descriptors(self) -> dict[str, object]:
        return self._module_state.type_object_constructor_table_descriptors

    @_type_object_constructor_table_descriptors.setter
    def _type_object_constructor_table_descriptors(
        self, value: dict[str, object]
    ) -> None:
        self._module_state.type_object_constructor_table_descriptors = value

    @property
    def _type_object_result_layout_descriptors(self) -> dict[str, object]:
        return self._module_state.type_object_result_layout_descriptors

    @_type_object_result_layout_descriptors.setter
    def _type_object_result_layout_descriptors(
        self, value: dict[str, object]
    ) -> None:
        self._module_state.type_object_result_layout_descriptors = value

    @property
    def _external_dependency_value_type_origins(self) -> dict[str, str]:
        return self._module_state.external_dependency_value_type_origins

    @_external_dependency_value_type_origins.setter
    def _external_dependency_value_type_origins(self, value: dict[str, str]) -> None:
        self._module_state.external_dependency_value_type_origins = value

    @property
    def _builder(self) -> object | None:
        return self._module_state.builder

    @_builder.setter
    def _builder(self, value: object | None) -> None:
        self._module_state.builder = value

    @property
    def _global_strs(self) -> list[ContainerIRValueLike]:
        return self._module_state.global_strs

    @_global_strs.setter
    def _global_strs(self, value: list[ContainerIRValueLike]) -> None:
        self._module_state.global_strs = value

    @property
    def _unsigned_values(self) -> set[str]:
        return self._module_state.unsigned_values

    @_unsigned_values.setter
    def _unsigned_values(self, value: set[str]) -> None:
        self._module_state.unsigned_values = value

    @property
    def _known_nonnull_values(self) -> set[object]:
        return self._module_state.known_nonnull_values

    @_known_nonnull_values.setter
    def _known_nonnull_values(self, value: set[object]) -> None:
        self._module_state.known_nonnull_values = value

    @property
    def _callable_storage_abi_resolver(self) -> CallableStorageAbiResolver | None:
        return self._module_state.callable_storage_abi_resolver

    @_callable_storage_abi_resolver.setter
    def _callable_storage_abi_resolver(
        self, value: CallableStorageAbiResolver | None
    ) -> None:
        self._module_state.callable_storage_abi_resolver = value

    @property
    def _hir_classes(self) -> list[HirClass]:
        return self._declaration_context.classes

    @property
    def _hir_class_map(self) -> dict[str, HirClass]:
        return self._declaration_context.class_map

    @_hir_class_map.setter
    def _hir_class_map(self, value: dict[str, HirClass]) -> None:
        self._declaration_context.set_classes(value.values())

    @property
    def _hir_protocol_map(self) -> dict[str, HirProtocol]:
        return self._declaration_context.protocol_map
