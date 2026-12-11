"""Implement DWARF ``DIBuilder`` metadata construction for the native IR provider."""

from __future__ import annotations

import ctypes
from collections.abc import Sequence

from cyc.codegen.native_ir_provider_handles import (
    NativeIRHandle,
    native_ir_pointer,
)
from cyc.codegen.native_ir_provider_host import NativeIRProviderHost

__all__: list[str] = ["NativeIRProviderDebugInfoMixin"]


def _optional_pointer(value: object | None) -> object:
    """Convert an optional handle to a nullable C ABI pointer."""

    if value is None:
        return ctypes.c_void_p(0)
    return native_ir_pointer(value)


def _pointer_array(values: Sequence[object]) -> object | None:
    """Convert a sequence of handles to a C ABI ``void**`` pointer array."""

    if not values:
        return None
    array_type = ctypes.c_void_p * len(values)
    return array_type(*(native_ir_pointer(value) for value in values))


class NativeIRProviderDebugInfoMixin(NativeIRProviderHost):
    """Provide DWARF compile unit, type, location, and variable declaration capabilities through the narrow ``lljit`` C ABI."""

    def debug_builder_create(
        self,
        module: object,
        filename: str,
        directory: str,
        producer: str = "cyc",
        *,
        is_optimized: bool = False,
    ) -> NativeIRHandle:
        """Create a DWARF debug builder and root compile unit for the target module."""

        return self.native_call_handle(
            "lljit_cy_ir_debug_builder_create",
            native_ir_pointer(module),
            filename.encode("utf-8"),
            directory.encode("utf-8"),
            producer.encode("utf-8"),
            int(is_optimized),
            kind="debug_builder",
            class_names=("DIBuilder",),
        )

    def debug_builder_finalize(self, debug_builder: object) -> None:
        """Finalize the ``DIBuilder`` metadata graph for the current module."""

        self.native_call_status(
            "lljit_cy_ir_debug_builder_finalize",
            native_ir_pointer(debug_builder),
        )

    def debug_default_file(self, debug_builder: object) -> NativeIRHandle:
        """Return the ``DIFile`` scope for the compile unit's default source file."""

        return self.native_call_handle(
            "lljit_cy_ir_debug_default_file",
            native_ir_pointer(debug_builder),
            kind="di_scope",
            class_names=("DIFile", "DIScope"),
        )

    def debug_file(
        self,
        debug_builder: object,
        filename: str,
        directory: str,
    ) -> NativeIRHandle:
        """Create a ``DIFile`` scope for the specified source file path."""

        return self.native_call_handle(
            "lljit_cy_ir_debug_file",
            native_ir_pointer(debug_builder),
            filename.encode("utf-8"),
            directory.encode("utf-8"),
            kind="di_scope",
            class_names=("DIFile", "DIScope"),
        )

    def debug_basic_type(
        self,
        debug_builder: object,
        name: str,
        size_in_bits: int,
        dwarf_encoding: int,
    ) -> NativeIRHandle:
        """Create a primitive scalar ``DIBasicType``."""

        return self.native_call_handle(
            "lljit_cy_ir_debug_basic_type",
            native_ir_pointer(debug_builder),
            name.encode("utf-8"),
            int(size_in_bits),
            int(dwarf_encoding),
            kind="di_type",
            class_names=("DIBasicType", "DIType"),
        )

    def debug_pointer_type(
        self,
        debug_builder: object,
        pointee_type: object | None,
        name: str = "",
    ) -> NativeIRHandle:
        """Create a pointer ``DIDerivedType``; a null pointee represents ``void*``."""

        return self.native_call_handle(
            "lljit_cy_ir_debug_pointer_type",
            native_ir_pointer(debug_builder),
            _optional_pointer(pointee_type),
            name.encode("utf-8"),
            kind="di_type",
            class_names=("DIDerivedType", "DIType"),
        )

    def debug_array_type(
        self,
        debug_builder: object,
        element_type: object,
        element_count: int,
        ir_array_type: object,
    ) -> NativeIRHandle:
        """Create a fixed-length array ``DICompositeType`` according to the LLVM DataLayout."""

        return self.native_call_handle(
            "lljit_cy_ir_debug_array_type",
            native_ir_pointer(debug_builder),
            native_ir_pointer(element_type),
            int(element_count),
            native_ir_pointer(ir_array_type),
            kind="di_type",
            class_names=("DICompositeType", "DIType"),
        )

    def debug_struct_type(
        self,
        debug_builder: object,
        file_scope: object,
        name: str,
        line: int,
        ir_struct_type: object,
        member_names: Sequence[str],
        member_types: Sequence[object],
    ) -> NativeIRHandle:
        """Create a struct ``DICompositeType`` using exact offsets from the LLVM StructLayout."""

        names_tuple = tuple(member_names)
        types_tuple = tuple(member_types)
        if len(names_tuple) != len(types_tuple):
            raise ValueError("DWARF struct member_names and member_types length mismatch")
        encoded_names = [item.encode("utf-8") for item in names_tuple]
        c_names: object | None = None
        if encoded_names:
            c_name_array = ctypes.c_char_p * len(encoded_names)
            c_names = c_name_array(*encoded_names)
        return self.native_call_handle(
            "lljit_cy_ir_debug_struct_type",
            native_ir_pointer(debug_builder),
            native_ir_pointer(file_scope),
            name.encode("utf-8"),
            int(line),
            native_ir_pointer(ir_struct_type),
            c_names,
            _pointer_array(types_tuple),
            len(types_tuple),
            kind="di_type",
            class_names=("DICompositeType", "DIType"),
        )

    def debug_function(
        self,
        debug_builder: object,
        file_scope: object,
        function_value: object,
        name: str,
        linkage_name: str,
        line: int,
        scope_line: int,
        return_type: object | None,
        param_types: Sequence[object],
        *,
        is_local_to_unit: bool = False,
        is_optimized: bool = False,
    ) -> NativeIRHandle:
        """Create and attach a function ``DISubprogram``, returning its local lexical scope."""

        params_tuple = tuple(param_types)
        return self.native_call_handle(
            "lljit_cy_ir_debug_function",
            native_ir_pointer(debug_builder),
            native_ir_pointer(file_scope),
            native_ir_pointer(function_value),
            name.encode("utf-8"),
            linkage_name.encode("utf-8"),
            int(line),
            int(scope_line),
            _optional_pointer(return_type),
            _pointer_array(params_tuple),
            len(params_tuple),
            int(is_local_to_unit),
            int(is_optimized),
            kind="di_scope",
            class_names=("DISubprogram", "DILocalScope", "DIScope"),
        )

    def builder_set_debug_location(
        self,
        builder: object,
        local_scope: object,
        line: int,
        column: int,
    ) -> None:
        """Set the current instruction source location on the IRBuilder; ``line=0`` denotes a compiler-synthesized instruction."""

        self.native_call_status(
            "lljit_cy_ir_builder_set_debug_location",
            native_ir_pointer(builder),
            native_ir_pointer(local_scope),
            int(line),
            int(column),
        )

    def builder_clear_debug_location(self, builder: object) -> None:
        """Clear the debug location currently attached to the IRBuilder."""

        self.native_call_status(
            "lljit_cy_ir_builder_clear_debug_location",
            native_ir_pointer(builder),
        )

    def debug_declare_local(
        self,
        debug_builder: object,
        local_scope: object,
        file_scope: object,
        storage_value: object,
        insert_block: object,
        name: str,
        line: int,
        var_type: object,
        *,
        arg_index_1based: int = 0,
    ) -> None:
        """Insert a DWARF variable location declaration for a local or parameter stack slot at the end of the specified basic block."""

        self.native_call_status(
            "lljit_cy_ir_debug_declare_local",
            native_ir_pointer(debug_builder),
            native_ir_pointer(local_scope),
            native_ir_pointer(file_scope),
            native_ir_pointer(storage_value),
            native_ir_pointer(insert_block),
            name.encode("utf-8"),
            int(line),
            int(arg_index_1based),
            native_ir_pointer(var_type),
        )
