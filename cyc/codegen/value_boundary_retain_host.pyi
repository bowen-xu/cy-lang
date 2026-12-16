"""Static host protocol for value-boundary retain and fixed-size array copy codegen."""

from typing import Protocol

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.hir.nodes import (
    HirArrayType,
    HirFuncType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirVariantType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirOperand, MirVar

__all__: list[str] = ["ValueBoundaryRetainHost"]


class ValueBoundaryRetainHost(Protocol):
    """Declare the narrow LLVMCodeGen host contract needed for value-boundary retain and array copy."""

    def _get_operand(self, operand: MirOperand) -> ContainerIRValueLike: ...
    def _bind_mir_var(self, var: MirVar, value: object) -> ContainerIRValueLike: ...
    def _llvm_type(self, hir_type: HirType) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _is_pointer_type(self, value_type: object) -> bool: ...
    def _ptr_to(self, target_type: object) -> object: ...
    def _bitcast(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _load(self, ptr: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _null(self, llvm_type: object) -> ContainerIRValueLike: ...
    def _extract_value(
        self, agg: object, index: int, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _insert_value(
        self, agg: object, value: object, index: int, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _coerce_value_to_type(
        self, value: object, target_type: object
    ) -> ContainerIRValueLike: ...
    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...
    def _emit_callable_copy_value(
        self,
        value: ContainerIRValueLike,
        hir_type: HirFuncType,
        *,
        clean: bool,
    ) -> ContainerIRValueLike: ...
    def _retain_variant_for_value_boundary(
        self,
        value: ContainerIRValueLike,
        variant_type: HirVariantType | HirUnionType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike: ...
    def _tuple_member_needs_owned_cleanup(self, hir_type: HirType) -> bool: ...
    def _retain_tuple_for_value_boundary(
        self,
        value: ContainerIRValueLike,
        tuple_type: HirTupleType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike: ...
    def _class_needs_owned_copy(self, hir_type: HirType) -> bool: ...
    def _retain_class_for_value_boundary(
        self,
        value: ContainerIRValueLike,
        hir_type: HirType,
        source_var: MirVar | None = None,
    ) -> ContainerIRValueLike: ...
    def _retain_value_for_container_boundary(
        self,
        value: ContainerIRValueLike,
        hir_type: HirType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike: ...
    def _retain_array_for_value_boundary(
        self,
        value: ContainerIRValueLike,
        array_type: HirArrayType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_array_copy(self, instr: MirInstr) -> None: ...
