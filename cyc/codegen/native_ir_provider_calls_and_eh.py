"""实现 native IR provider 的 call、invoke 与 zero-cost EH builder 职责。"""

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
    """把 call argument handles 转换为 C ABI 指针数组。"""

    if not values:
        return None
    array_type = ctypes.c_void_p * len(values)
    return array_type(*(native_ir_pointer(value) for value in values))


class NativeIRProviderCallsAndEHMixin(NativeIRProviderHost):
    """提供 direct call、invoke、landingpad 与 resume capability。"""

    def builder_call(
        self,
        builder: object,
        function: object,
        arguments: Sequence[object],
        name: str = "",
    ) -> NativeIRHandle:
        """生成 direct 或 function-pointer call。"""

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
        """生成带 normal/unwind successors 的 invoke。"""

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
        """生成可继续添加 catch clause 的 landingpad。"""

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
        """生成 zero-cost EH resume terminator。"""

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
        """向 landingpad 添加类型安全的 native catch clause。"""

        self.native_call_status(
            "lljit_cy_ir_landingpad_add_catch_clause",
            native_ir_pointer(landingpad),
            native_ir_pointer(clause.value),
        )
