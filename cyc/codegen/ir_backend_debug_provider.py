"""Declare optional DWARF debug info construction protocol supported by LLVM IR backends."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendDebugInfoProvider"]


@runtime_checkable
class IRBackendDebugInfoProvider(Protocol):
    """Declare narrow opaque DWARF metadata capability wrapping ``llvm::DIBuilder``."""

    def debug_builder_create(
        self,
        module: object,
        filename: str,
        directory: str,
        producer: str = "cyc",
        *,
        is_optimized: bool = False,
    ) -> object:
        """Create a DWARF debug builder and root compile unit for the target module."""

        ...

    def debug_builder_finalize(self, debug_builder: object) -> None:
        """Finalize the DIBuilder metadata graph before serializing or compiling the module."""

        ...

    def debug_default_file(self, debug_builder: object) -> object:
        """Return the ``DIFile`` scope corresponding to the compile unit's default source file."""

        ...

    def debug_file(
        self,
        debug_builder: object,
        filename: str,
        directory: str,
    ) -> object:
        """Create a ``DIFile`` scope for the specified source file path."""

        ...

    def debug_basic_type(
        self,
        debug_builder: object,
        name: str,
        size_in_bits: int,
        dwarf_encoding: int,
    ) -> object:
        """Create a basic scalar ``DIBasicType``."""

        ...

    def debug_pointer_type(
        self,
        debug_builder: object,
        pointee_type: object | None,
        name: str = "",
    ) -> object:
        """Create a pointer ``DIDerivedType``; represents ``void*`` when pointee is None."""

        ...

    def debug_array_type(
        self,
        debug_builder: object,
        element_type: object,
        element_count: int,
        ir_array_type: object,
    ) -> object:
        """Create a fixed-length array ``DICompositeType`` according to LLVM DataLayout."""

        ...

    def debug_struct_type(
        self,
        debug_builder: object,
        file_scope: object,
        name: str,
        line: int,
        ir_struct_type: object,
        member_names: Sequence[str],
        member_types: Sequence[object],
    ) -> object:
        """Create a struct ``DICompositeType`` with exact offsets according to LLVM StructLayout."""

        ...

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
    ) -> object:
        """Create and attach a function ``DISubprogram``, returning its local lexical scope."""

        ...

    def builder_set_debug_location(
        self,
        builder: object,
        local_scope: object,
        line: int,
        column: int,
    ) -> None:
        """Set the current IRBuilder instruction source location; ``line=0`` indicates a compiler-synthesized instruction."""

        ...

    def builder_clear_debug_location(self, builder: object) -> None:
        """Clear the debug location currently attached to IRBuilder."""

        ...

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

        ...
