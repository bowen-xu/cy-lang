"""Class layout codegen orchestration with an explicit LLVM host boundary."""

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

__all__: list[str] = [
    "class_field_callable_storage_metadata",
    "class_field_clean_storage_abi",
    "declare_class_type",
    "llvm_class_field_type",
    "ordered_class_field_names_for_codegen",
    "ordered_class_field_types_for_codegen",
]


def declare_class_type(host: ClassCodegenHost, cls: HirClass) -> None:
    """Declare one LLVM struct layout from the resolved class metadata."""

    field_names = ordered_class_field_names_for_codegen(host, cls)
    field_types_by_name = ordered_class_field_types(cls, host._hir_class_map)
    field_types: list[object] = []
    for field_name in field_names:
        field_type = field_types_by_name.get(field_name)
        field_types.append(llvm_class_field_type(host, cls, field_name, field_type))

    if not field_types:
        field_types = [host._int64]
    host._class_types[cls.name] = host._struct_type(field_types)


def llvm_class_field_type(
    host: ClassCodegenHost,
    cls: HirClass,
    field_name: str,
    field_type: HirType | None,
) -> object:
    """Return the LLVM type for one class field and its callable ABI metadata."""

    storage_abi = class_field_clean_storage_abi(host, cls, field_name)
    if storage_abi is not None and field_type is not None:
        return host._llvm_type_for_callable_storage_abi(field_type, storage_abi)

    metadata = class_field_callable_storage_metadata(host, cls, field_name)
    if (
        isinstance(field_type, HirFuncType)
        and metadata is not None
        and field_name in metadata.clean_field_names
    ):
        return host._llvm_clean_callable_type(field_type)
    if (
        isinstance(field_type, HirTupleType)
        and metadata is not None
        and field_name in metadata.tuple_field_abis
    ):
        return host._llvm_tuple_type_for_abi(
            field_type,
            elem_callable_abis=metadata.tuple_field_abis[field_name],
        )
    return host._llvm_type(field_type)


def class_field_clean_storage_abi(
    host: ClassCodegenHost,
    cls: HirClass,
    field_name: str,
) -> CallableStorageAbi | None:
    """Return recursive callable-storage ABI metadata for one class field."""

    metadata = class_field_callable_storage_metadata(host, cls, field_name)
    if metadata is None:
        return None
    return metadata.field_storage_abis.get(field_name)


def class_field_callable_storage_metadata(
    host: ClassCodegenHost,
    cls: HirClass,
    field_name: str,
) -> ClassCallableFieldStorageMetadata | None:
    """Find the callable-storage metadata owner along a class inheritance chain."""

    for scan_cls in class_inheritance_chain(cls, host._hir_class_map):
        metadata = host._callable_abi_metadata.class_callable_field_storage.get(
            scan_cls.name
        )
        if metadata is not None and (
            field_name in metadata.field_storage_abis
            or field_name in metadata.clean_field_names
            or field_name in metadata.tuple_field_abis
        ):
            return metadata
    return None


def ordered_class_field_types_for_codegen(
    host: ClassCodegenHost,
    cls: HirClass,
) -> list[HirType | None]:
    """Return ordered class field types for codegen consumers."""

    field_types = ordered_class_field_types(cls, host._hir_class_map)
    return [field_types.get(name) for name in ordered_class_field_names_for_codegen(host, cls)]


def ordered_class_field_names_for_codegen(
    host: ClassCodegenHost,
    cls: HirClass,
) -> list[str]:
    """Return ordered class field names for codegen consumers."""

    return ordered_class_field_names(cls, host._hir_class_map)
