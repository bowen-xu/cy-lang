"""Native IR provider 的 control_flow capability 分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.native_ir_provider import (
    ctypes,
)

class _NativeIrProviderControlFlow01:
    """封装 control_flow 相关的 native provider 适配。"""

    def append_basic_block(self, function, name: str):
        return self._call_handle(
            self._native.lljit_cy_ir_append_basic_block,
            ctypes.c_void_p(function.ptr),
            str(name).encode("utf-8"),
            kind="block",
            class_names=("BasicBlock",),
        )

    def block_is_terminated(self, block) -> bool:
        return bool(self._take_u64_result(self._native.lljit_cy_ir_block_is_terminated(ctypes.c_void_p(block.ptr))))

    def block_is_empty(self, block) -> bool:
        return bool(self._take_u64_result(self._native.lljit_cy_ir_block_is_empty(ctypes.c_void_p(block.ptr))))

    def block_name(self, block) -> str:
        self._require_open()
        return self._take_string_result(self._native.lljit_cy_ir_block_name(ctypes.c_void_p(block.ptr)))

    def builder_at(self, block):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_at,
            ctypes.c_void_p(block.ptr),
            kind="builder",
            class_names=("IRBuilder",),
        )

    def builder_position_at_end(self, builder, block) -> None:
        self._call_status(
            self._native.lljit_cy_ir_builder_position_at_end,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(block.ptr),
        )

    def builder_current_block(self, builder):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_current_block,
            ctypes.c_void_p(builder.ptr),
            kind="block",
            class_names=("BasicBlock",),
        )

    def builder_current_function(self, builder):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_current_function,
            ctypes.c_void_p(builder.ptr),
            kind="value",
            class_names=("Function", "Value"),
        )

    def builder_return(self, builder, value):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_return,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_return_void(self, builder):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_return_void,
            ctypes.c_void_p(builder.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_unreachable(self, builder):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_unreachable,
            ctypes.c_void_p(builder.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_branch(self, builder, target_block):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_branch,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(target_block.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_conditional_branch(self, builder, condition, true_block, false_block):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_conditional_branch,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(condition.ptr),
            ctypes.c_void_p(true_block.ptr),
            ctypes.c_void_p(false_block.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_switch(self, builder, value, default_block):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_switch,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(default_block.ptr),
            kind="value",
            class_names=("SwitchInst", "Instruction", "Value"),
            supports_add_case=True,
        )
