"""Implement call, invoke, and zero-cost EH builder responsibilities for the native IR provider."""

from __future__ import annotations

import ctypes
from collections.abc import Sequence

from cyc.codegen.native_ir_provider_handles import (
    NativeIRCatchClause,
    NativeIRHandle,
    native_ir_pointer,
)
from cyc.codegen.native_ir_provider_host import NativeIRProviderHost

__all__: list[str] = ["NativeIRProviderCallsAndEHMixin"]


def _pointer_array(values: Sequence[object]) -> object | None:
    """Convert call argument handles into a C ABI pointer array."""

    if not values:
        return None
    array_type = ctypes.c_void_p * len(values)
    return array_type(*(native_ir_pointer(value) for value in values))


class NativeIRProviderCallsAndEHMixin(NativeIRProviderHost):
    """Provide direct call, invoke, landingpad, and resume capabilities."""

    def builder_call(
        self,
        builder: object,
        function: object,
        arguments: Sequence[object],
        name: str = "",
    ) -> NativeIRHandle:
        """Emit a direct or function-pointer call."""

        argument_values = tuple(arguments)
        return self.native_call_handle(
            "lljit_cy_ir_builder_call",
            native_ir_pointer(builder),
            native_ir_pointer(function),
            _pointer_array(argument_values),
            len(argument_values),
            name.encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_invoke(
        self,
        builder: object,
        function: object,
        arguments: Sequence[object],
        normal_block: object,
        unwind_block: object,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit an invoke with normal/unwind successors."""

        argument_values = tuple(arguments)
        return self.native_call_handle(
            "lljit_cy_ir_builder_invoke",
            native_ir_pointer(builder),
            native_ir_pointer(function),
            _pointer_array(argument_values),
            len(argument_values),
            native_ir_pointer(normal_block),
            native_ir_pointer(unwind_block),
            name.encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_landingpad(
        self,
        builder: object,
        typ: object,
        name: str = "",
        cleanup: bool = False,
    ) -> NativeIRHandle:
        """Emit a landingpad to which catch clauses can still be added."""

        return self.native_call_handle(
            "lljit_cy_ir_builder_landingpad",
            native_ir_pointer(builder),
            native_ir_pointer(typ),
            name.encode("utf-8"),
            int(cleanup),
            kind="value",
            class_names=("LandingPadInst", "Instruction", "Value"),
            supports_add_clause=True,
        )

    def builder_resume(self, builder: object, value: object) -> NativeIRHandle:
        """Emit a zero-cost EH resume terminator."""

        return self.native_call_handle(
            "lljit_cy_ir_builder_resume",
            native_ir_pointer(builder),
            native_ir_pointer(value),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def landingpad_add_clause(
        self,
        landingpad: NativeIRHandle,
        clause: NativeIRCatchClause,
    ) -> None:
        """Add a type-safe native catch clause to a landingpad."""

        self.native_call_status(
            "lljit_cy_ir_landingpad_add_catch_clause",
            native_ir_pointer(landingpad),
            native_ir_pointer(clause.value),
        )
