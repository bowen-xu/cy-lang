"""Construct the runtime aggregate LLVM types used by code generation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

__all__: list[str] = [
    "PrimitiveCodegenTypeCallbacks",
    "PrimitiveCodegenTypeSet",
    "RuntimeAbiTypeCallbacks",
    "RuntimeAbiTypeSet",
    "initialize_primitive_types",
    "initialize_runtime_abi_types",
]


@dataclass(frozen=True, slots=True)
class PrimitiveCodegenTypeCallbacks:
    """Backend factories required to create primitive codegen types."""

    int_type: Callable[[int], object]
    float_type: Callable[[], object]
    double_type: Callable[[], object]
    void_type: Callable[[], object]
    ptr_to: Callable[[object], object]


@dataclass(frozen=True, slots=True)
class PrimitiveCodegenTypeSet:
    """Primitive LLVM types shared by runtime ABI construction and emitters."""

    int64: object
    int32: object
    int16: object
    int8: object
    int1: object
    float: object
    double: object
    void: object
    ptr: object


@dataclass(frozen=True, slots=True)
class RuntimeAbiTypeCallbacks:
    """Backend operations required to construct runtime aggregate types."""

    ptr_to: Callable[[object], object]
    struct_type: Callable[[list[object]], object]
    int8: object
    int64: object


@dataclass(frozen=True, slots=True)
class RuntimeAbiTypeSet:
    """Runtime and interface aggregate types owned by the codegen session."""

    str_type: object
    vfn_ptr_type: object
    vtable_type: object
    vref_witness_descriptor_type: object
    vref_witness_lookup_entry_type: object
    type_object_static_witness_entry_type: object
    type_object_constructor_entry_type: object
    type_object_dispatch_table_descriptor_type: object
    type_object_result_layout_descriptor_type: object
    type_object_owned_result_type: object
    interface_abi_module_manifest_type: object
    vref_type: object


def initialize_primitive_types(
    callbacks: PrimitiveCodegenTypeCallbacks,
) -> PrimitiveCodegenTypeSet:
    """Build the scalar and opaque pointer types used by the codegen session."""

    int64 = callbacks.int_type(64)
    int32 = callbacks.int_type(32)
    int16 = callbacks.int_type(16)
    int8 = callbacks.int_type(8)
    int1 = callbacks.int_type(1)
    return PrimitiveCodegenTypeSet(
        int64=int64,
        int32=int32,
        int16=int16,
        int8=int8,
        int1=int1,
        float=callbacks.float_type(),
        double=callbacks.double_type(),
        void=callbacks.void_type(),
        ptr=callbacks.ptr_to(int64),
    )


def initialize_runtime_abi_types(
    callbacks: RuntimeAbiTypeCallbacks,
) -> RuntimeAbiTypeSet:
    """Build runtime aggregate types in dependency order."""

    ptr_to = callbacks.ptr_to
    struct_type = callbacks.struct_type
    int8 = callbacks.int8
    int64 = callbacks.int64

    str_type = struct_type([ptr_to(int8), int64])
    vfn_ptr_type = ptr_to(int8)
    vtable_type = struct_type(
        [ptr_to(vfn_ptr_type), ptr_to(vfn_ptr_type), int64, int64]
    )
    vref_witness_descriptor_type = struct_type(
        [
            int64,
            int64,
            int64,
            int64,
            ptr_to(vfn_ptr_type),
            ptr_to(vfn_ptr_type),
            ptr_to(vtable_type),
        ]
    )
    vref_witness_lookup_entry_type = struct_type(
        [int64, int64, ptr_to(vtable_type)]
    )
    type_object_static_witness_entry_type = struct_type([int64, ptr_to(int8)])
    type_object_constructor_entry_type = struct_type(
        [int64, int64, ptr_to(int8)]
    )
    type_object_dispatch_table_descriptor_type = struct_type(
        [int64, int64, int64, int64, ptr_to(int8)]
    )
    type_object_result_layout_descriptor_type = struct_type(
        [int64, int64, int64, int64, ptr_to(int8)]
    )
    type_object_owned_result_type = struct_type(
        [int64, ptr_to(int8), ptr_to(type_object_result_layout_descriptor_type)]
    )
    interface_abi_module_manifest_type = struct_type(
        [
            int64,
            int64,
            int64,
            ptr_to(int8),
            int64,
            ptr_to(int8),
            int64,
            ptr_to(int8),
        ]
    )
    vref_type = struct_type([ptr_to(int8), ptr_to(vtable_type)])
    return RuntimeAbiTypeSet(
        str_type=str_type,
        vfn_ptr_type=vfn_ptr_type,
        vtable_type=vtable_type,
        vref_witness_descriptor_type=vref_witness_descriptor_type,
        vref_witness_lookup_entry_type=vref_witness_lookup_entry_type,
        type_object_static_witness_entry_type=type_object_static_witness_entry_type,
        type_object_constructor_entry_type=type_object_constructor_entry_type,
        type_object_dispatch_table_descriptor_type=type_object_dispatch_table_descriptor_type,
        type_object_result_layout_descriptor_type=type_object_result_layout_descriptor_type,
        type_object_owned_result_type=type_object_owned_result_type,
        interface_abi_module_manifest_type=interface_abi_module_manifest_type,
        vref_type=vref_type,
    )
