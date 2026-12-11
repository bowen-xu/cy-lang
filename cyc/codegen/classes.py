"""LLVM struct declaration helpers for Cy classes."""

from __future__ import annotations

from cyc.codegen.class_codegen_host import ClassCodegenHost
from cyc.hir.class_layout import (
    class_inheritance_chain,
    ordered_class_field_names,
    ordered_class_field_types,
)
from cyc.hir.nodes import HirClass, HirFuncType, HirTupleType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.module_abi import ClassCallableFieldStorageMetadata

__all__: list[str] = ["ClassTypeCodegenMixin"]


class ClassTypeCodegenMixin:
    """Declare LLVM class struct layouts from HIR class metadata."""

    def _declare_class_type(self: ClassCodegenHost, cls: HirClass) -> None:
        """Declare LLVM struct type for a class. Also handles inheritance."""
        field_names = self._ordered_class_field_names(cls)
        field_types_by_name = ordered_class_field_types(cls, self._hir_class_map)
        field_types: list[object] = []
        for field_name in field_names:
            field_type = field_types_by_name.get(field_name)
            field_types.append(self._llvm_class_field_type(cls, field_name, field_type))

        if not field_types:
            field_types = [self._int64]
        self._class_types[cls.name] = self._struct_type(field_types)

    def _llvm_class_field_type(
        self: ClassCodegenHost,
        cls: HirClass,
        field_name: str,
        field_type: HirType | None,
    ) -> object:
        """Return the LLVM type of a class field under the module callable ABI."""

        storage_abi = self._class_field_clean_storage_abi(cls, field_name)
        if storage_abi is not None and field_type is not None:
            return self._llvm_type_for_callable_storage_abi(field_type, storage_abi)

        metadata = self._class_field_callable_storage_metadata(cls, field_name)
        if (
            isinstance(field_type, HirFuncType)
            and metadata is not None
            and field_name in metadata.clean_field_names
        ):
            return self._llvm_clean_callable_type(field_type)
        if (
            isinstance(field_type, HirTupleType)
            and metadata is not None
            and field_name in metadata.tuple_field_abis
        ):
            return self._llvm_tuple_type_for_abi(
                field_type,
                elem_callable_abis=metadata.tuple_field_abis[field_name],
            )
        return self._llvm_type(field_type)

    def _class_field_clean_storage_abi(
        self: ClassCodegenHost,
        cls: HirClass,
        field_name: str,
    ) -> CallableStorageAbi | None:
        """Return the recursive callable storage ABI of a class field."""

        metadata = self._class_field_callable_storage_metadata(cls, field_name)
        if metadata is None:
            return None
        return metadata.field_storage_abis.get(field_name)

    def _class_field_callable_storage_metadata(
        self: ClassCodegenHost,
        cls: HirClass,
        field_name: str,
    ) -> ClassCallableFieldStorageMetadata | None:
        """Look up callable ABI metadata owning the specified field along the inheritance chain."""

        for scan_cls in class_inheritance_chain(cls, self._hir_class_map):
            metadata = self._callable_abi_metadata.class_callable_field_storage.get(
                scan_cls.name
            )
            if metadata is not None and (
                field_name in metadata.field_storage_abis
                or field_name in metadata.clean_field_names
                or field_name in metadata.tuple_field_abis
            ):
                return metadata
        return None

    def _ordered_class_field_types(
        self: ClassCodegenHost,
        cls: HirClass,
    ) -> list[HirType | None]:
        field_types = ordered_class_field_types(cls, self._hir_class_map)
        return [field_types.get(name) for name in self._ordered_class_field_names(cls)]

    def _ordered_class_field_names(self: ClassCodegenHost, cls: HirClass) -> list[str]:
        return ordered_class_field_names(cls, self._hir_class_map)
