"""Declare static host capabilities consumed by class layout codegen fragments."""

from collections.abc import Iterable
from typing import Protocol

from cyc.hir.nodes import HirClass, HirFuncType, HirTupleType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.module_abi import ClassCallableFieldStorageMetadata, MirCallableAbiMetadata

__all__: list[str] = ["ClassCodegenHost"]


class ClassCodegenHost(Protocol):
    """Declare HIR metadata and LLVM type providers required for class layout."""

    _callable_abi_metadata: MirCallableAbiMetadata
    @property
    def _class_types(self) -> dict[str, object]: ...
    @property
    def _hir_class_map(self) -> dict[str, HirClass]: ...
    _int64: object

    def _class_field_callable_storage_metadata(
        self,
        cls: HirClass,
        field_name: str,
    ) -> ClassCallableFieldStorageMetadata | None: ...
    def _class_field_clean_storage_abi(
        self,
        cls: HirClass,
        field_name: str,
    ) -> CallableStorageAbi | None: ...
    def _declare_class_type(self, cls: HirClass) -> None: ...
    def _llvm_clean_callable_type(self, hir_type: HirFuncType) -> object: ...
    def _llvm_tuple_type_for_abi(
        self,
        hir_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
    ) -> object: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _ordered_class_field_names(self, cls: HirClass) -> list[str]: ...
    def _ordered_class_field_types(
        self,
        cls: HirClass,
    ) -> list[HirType | None]: ...
    def _struct_type(self, elements: Iterable[object]) -> object: ...
    def _llvm_class_field_type(
        self,
        cls: HirClass,
        field_name: str,
        field_type: HirType | None,
    ) -> object: ...
