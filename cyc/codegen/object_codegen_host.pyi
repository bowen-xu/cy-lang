"""Declare static host capabilities consumed by object/array lifecycle fragments."""

from collections.abc import Iterable
from typing import Protocol, override

from cyc.codegen.container_cleanup_contracts import OwnedArrayDestructorMetadata
from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.container_runtime_host import ContainerRuntimeHost
from cyc.codegen.variant_codegen_contracts import VariantInstructionMetadata
from cyc.hir.nodes import HirArrayType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.eh import MirHeapDeleteInvokeTerminator
from cyc.mir.ir import MirInstr, MirOperand, MirVar

__all__: list[str] = ["ObjectLifecycleCodegenHost"]


class ObjectLifecycleCodegenHost(ContainerRuntimeHost, Protocol):
    """Declare collaborating capabilities required for class object and fixed-array lifetime lowering."""

    @property
    @override
    def _class_types(self) -> dict[str, object]: ...
    @property
    @override
    def _func_cache(self) -> dict[str, object]: ...
    @property
    def _block_cache(self) -> dict[str, object]: ...
    def _invoke(
        self, function: object, args: Iterable[object], normal_block: object,
        unwind_block: object, *, name: str = "",
    ) -> ContainerIRValueLike: ...

    def _clean_callable_storage_abi(
        self, hir_type: HirType | None
    ) -> CallableStorageAbi | None: ...
    def _emit_new_object(self, instr: object) -> None: ...
    def _emit_new_array(self, instr: object) -> None: ...
    def _emit_placement_array(self, instr: object) -> None: ...
    def _emit_array_ctor_cleanup(self, instr: object) -> None: ...
    def _emit_delete_object(self, instr: object) -> None: ...
    def _emit_delete_array(self, instr: object) -> None: ...
    def _heap_delete_wrapper(self, instr: MirInstr) -> ContainerIRValueLike: ...
    def _heap_delete_arguments(self, instr: MirInstr, pointer: object) -> list[ContainerIRValueLike]: ...
    def _emit_heap_delete_invoke(self, terminator: MirHeapDeleteInvokeTerminator) -> None: ...

    def _bind_mir_var(
        self, variable: MirVar, value: object
    ) -> ContainerIRValueLike: ...
    def _get_global(self, name: str) -> ContainerIRValueLike: ...
    def _get_operand(self, operand: MirOperand | None) -> ContainerIRValueLike: ...

    def _array_element_needs_cleanup(self, array_type: HirArrayType) -> bool: ...
    def _array_static_size(self, hir_type: HirArrayType) -> int: ...
    def _emit_array_element_dtors(
        self,
        array_ptr: object,
        array_type: HirArrayType,
        meta: dict[str, object],
    ) -> None: ...
    def _emit_array_element_dtors_prefix(
        self,
        array_ptr: object,
        hir_type: HirArrayType,
        constructed_count: int,
        metadata: OwnedArrayDestructorMetadata | VariantInstructionMetadata | None = None,
    ) -> None: ...
    def _emit_default_array_element_ctors(
        self,
        array_ptr: object,
        array_type: HirArrayType,
        meta: dict[str, object],
    ) -> None: ...
    def _emit_dealloc(self, ptr: object, name: str) -> None: ...
    def _initialize_array_storage(
        self,
        array_ptr: object,
        array_type: HirArrayType,
        meta: dict[str, object],
    ) -> None: ...
    def _llvm_array_storage_type(
        self,
        hir_type: HirArrayType,
        metadata: OwnedArrayDestructorMetadata,
    ) -> object: ...
    def _object_lifecycle_arg_value(
        self, arg_var: MirVar
    ) -> ContainerIRValueLike: ...
    def _retain_value_for_container_boundary(
        self,
        value: ContainerIRValueLike,
        hir_type: HirType,
        source_var: object,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike: ...
    def _trap_if_null(self, value: object, label: str) -> None: ...
    def _ptrtoint(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _emit_owned_value_cleanup_from_ptr(
        self,
        ptr: object,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...
