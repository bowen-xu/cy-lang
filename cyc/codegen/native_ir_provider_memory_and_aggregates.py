"""Implement memory and aggregate builder responsibilities for the native IR provider."""

from __future__ import annotations

import ctypes
from collections.abc import Sequence

from cyc.codegen.native_ir_provider_contracts import NativeIRSymbol
from cyc.codegen.native_ir_provider_handles import NativeIRHandle, native_ir_pointer
from cyc.codegen.native_ir_provider_host import NativeIRProviderHost

__all__: list[str] = ["NativeIRProviderMemoryAndAggregatesMixin"]


def _pointer_array(values: Sequence[object]) -> object | None:
    """Convert a sequence of handles into a C ABI pointer array."""

    if not values:
        return None
    array_type = ctypes.c_void_p * len(values)
    return array_type(*(native_ir_pointer(value) for value in values))


class NativeIRProviderMemoryAndAggregatesMixin(NativeIRProviderHost):
    """Provide alloca, load/store, GEP, and aggregate value capabilities."""

    def builder_alloca(
        self,
        builder: object,
        typ: object,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit a stack allocation."""

        return self.native_call_handle(
            "lljit_cy_ir_builder_alloca",
            native_ir_pointer(builder),
            native_ir_pointer(typ),
            name.encode("utf-8"),
            kind="value",
            class_names=("AllocaInstr", "Instruction", "Value"),
        )

    def builder_load(
        self,
        builder: object,
        pointer: object,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit a load preserving pointee metadata."""

        return self._named_instruction(
            "lljit_cy_ir_builder_load",
            builder,
            native_ir_pointer(pointer),
            name=name,
        )

    def builder_store(
        self,
        builder: object,
        value: object,
        pointer: object,
    ) -> NativeIRHandle:
        """Emit a store instruction."""

        return self.native_call_handle(
            "lljit_cy_ir_builder_store",
            native_ir_pointer(builder),
            native_ir_pointer(value),
            native_ir_pointer(pointer),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_bitcast(
        self,
        builder: object,
        value: object,
        target_type: object,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit a bitcast preserving pointer metadata."""

        return self._named_instruction(
            "lljit_cy_ir_builder_bitcast",
            builder,
            native_ir_pointer(value),
            native_ir_pointer(target_type),
            name=name,
        )

    def builder_gep(
        self,
        builder: object,
        value: object,
        indices: Sequence[object],
        name: str = "",
    ) -> NativeIRHandle:
        """Emit a GEP preserving aggregate/pointee metadata."""

        index_values = tuple(indices)
        return self.native_call_handle(
            "lljit_cy_ir_builder_gep",
            native_ir_pointer(builder),
            native_ir_pointer(value),
            _pointer_array(index_values),
            len(index_values),
            name.encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_extract_value(
        self,
        builder: object,
        aggregate: object,
        index: int,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit an aggregate extractvalue."""

        return self._named_instruction(
            "lljit_cy_ir_builder_extract_value",
            builder,
            native_ir_pointer(aggregate),
            index,
            name=name,
        )

    def builder_insert_value(
        self,
        builder: object,
        aggregate: object,
        value: object,
        index: int,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit an aggregate insertvalue."""

        return self._named_instruction(
            "lljit_cy_ir_builder_insert_value",
            builder,
            native_ir_pointer(aggregate),
            native_ir_pointer(value),
            index,
            name=name,
        )

    def _named_instruction(
        self,
        symbol: NativeIRSymbol,
        builder: object,
        *arguments: object,
        name: str,
    ) -> NativeIRHandle:
        return self.native_call_handle(
            symbol,
            native_ir_pointer(builder),
            *arguments,
            name.encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )
