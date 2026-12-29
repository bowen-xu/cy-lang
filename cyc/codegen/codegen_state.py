"""Module-level caches and metadata lifecycle state for LLVM codegen."""

from __future__ import annotations

from dataclasses import dataclass, field

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.mir.callable_storage_abi import CallableStorageAbiResolver
from cyc.mir.ir import MirFunction
from cyc.mir.module_abi import MirCallableAbiMetadata

__all__: list[str] = ["CodegenModuleState"]


@dataclass(slots=True)
class CodegenModuleState:
    """Centrally owns caches, ABI metadata, and builders for a single LLVM module generation."""

    var_cache: dict[str, object] = field(default_factory=dict)
    mir_var_cache: dict[int, object] = field(default_factory=dict)
    block_cache: dict[str, object] = field(default_factory=dict)
    func_cache: dict[str, object] = field(default_factory=dict)
    mir_function_cache: dict[str, MirFunction] = field(default_factory=dict)
    global_var_cache: dict[str, object] = field(default_factory=dict)
    extra_personality_functions: dict[str, str] = field(default_factory=dict)
    class_types: dict[str, object] = field(default_factory=dict)
    callable_abi_metadata: MirCallableAbiMetadata = field(
        default_factory=MirCallableAbiMetadata
    )
    vref_witness_descriptors: dict[str, object] = field(default_factory=dict)
    vref_witness_lookup_entries: dict[tuple[int, int], object] = field(
        default_factory=dict
    )
    type_object_static_witness_table_descriptors: dict[str, object] = field(
        default_factory=dict
    )
    type_object_constructor_table_descriptors: dict[str, object] = field(
        default_factory=dict
    )
    type_object_result_layout_descriptors: dict[str, object] = field(
        default_factory=dict
    )
    external_dependency_value_type_origins: dict[str, str] = field(
        default_factory=dict
    )
    builder: object | None = None
    # Whether cleanup codegen is emitting the active-exception cleanup variant; set briefly
    # inside wrapper bodies and resume-cleanup paths to choose terminate as child unwind target.
    cleanup_active_unwind: bool = False
    cleanup_terminate_blocks: dict[str, object] = field(default_factory=dict)
    global_strs: list[ContainerIRValueLike] = field(default_factory=list)
    unsigned_values: set[str] = field(default_factory=set)
    known_nonnull_values: set[object] = field(default_factory=set)
    # Created on first use; every entry is resolved against the declaration class map.
    callable_storage_abi_resolver: CallableStorageAbiResolver | None = None
