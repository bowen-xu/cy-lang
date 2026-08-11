"""实现 native IR provider 的 basic block 与控制流职责。"""

from __future__ import annotations

from cyc.codegen.native_ir_provider_contracts import NativeIRSymbol
from cyc.codegen.native_ir_provider_handles import (
    NativeIRHandle,
    native_ir_pointer,
)
from cyc.codegen.native_ir_provider_host import NativeIRProviderHost

__all__: list[str] = ["NativeIRProviderControlFlowMixin"]


class NativeIRProviderControlFlowMixin(NativeIRProviderHost):
    """提供 block、builder insertion point 与 terminator capability。"""

    def append_basic_block(self, function: object, name: str) -> NativeIRHandle:
        """向 function 追加 basic block。"""

        return self.native_call_handle(
            "lljit_cy_ir_append_basic_block",
            native_ir_pointer(function),
            name.encode("utf-8"),
            kind="block",
            class_names=("BasicBlock",),
        )

    def block_is_terminated(self, block: object) -> bool:
        """返回 block 是否已有 terminator。"""

        return bool(
            self.native_call_u64(
                "lljit_cy_ir_block_is_terminated",
                native_ir_pointer(block),
            )
        )

    def block_is_empty(self, block: object) -> bool:
        """返回 block 是否没有 instruction。"""

        return bool(
            self.native_call_u64(
                "lljit_cy_ir_block_is_empty",
                native_ir_pointer(block),
            )
        )

    def block_name(self, block: object) -> str:
        """返回 block 名称。"""

        return self.native_call_string(
            "lljit_cy_ir_block_name", native_ir_pointer(block)
        )

    def builder_at(self, block: object) -> NativeIRHandle:
        """创建定位到指定 block 的 IR builder。"""

        return self.native_call_handle(
            "lljit_cy_ir_builder_at",
            native_ir_pointer(block),
            kind="builder",
            class_names=("IRBuilder",),
        )

    def builder_position_at_end(self, builder: object, block: object) -> None:
        """把 builder insertion point 移到 block 末尾。"""

        self.native_call_status(
            "lljit_cy_ir_builder_position_at_end",
            native_ir_pointer(builder),
            native_ir_pointer(block),
        )

    def builder_current_block(self, builder: object) -> NativeIRHandle:
        """返回 builder 当前 block。"""

        return self.native_call_handle(
            "lljit_cy_ir_builder_current_block",
            native_ir_pointer(builder),
            kind="block",
            class_names=("BasicBlock",),
        )

    def builder_current_function(self, builder: object) -> NativeIRHandle:
        """返回 builder 当前 function。"""

        return self.native_call_handle(
            "lljit_cy_ir_builder_current_function",
            native_ir_pointer(builder),
            kind="value",
            class_names=("Function", "Value"),
        )

    def builder_return(self, builder: object, value: object) -> NativeIRHandle:
        """生成带返回值的 return terminator。"""

        return self._terminator(
            "lljit_cy_ir_builder_return",
            builder,
            native_ir_pointer(value),
        )

    def builder_return_void(self, builder: object) -> NativeIRHandle:
        """生成 void return terminator。"""

        return self._terminator("lljit_cy_ir_builder_return_void", builder)

    def builder_unreachable(self, builder: object) -> NativeIRHandle:
        """生成 unreachable terminator。"""

        return self._terminator("lljit_cy_ir_builder_unreachable", builder)

    def builder_branch(self, builder: object, target_block: object) -> NativeIRHandle:
        """生成无条件 branch。"""

        return self._terminator(
            "lljit_cy_ir_builder_branch",
            builder,
            native_ir_pointer(target_block),
        )

    def builder_conditional_branch(
        self,
        builder: object,
        condition: object,
        true_block: object,
        false_block: object,
    ) -> NativeIRHandle:
        """生成条件 branch。"""

        return self._terminator(
            "lljit_cy_ir_builder_conditional_branch",
            builder,
            native_ir_pointer(condition),
            native_ir_pointer(true_block),
            native_ir_pointer(false_block),
        )

    def builder_switch(
        self,
        builder: object,
        value: object,
        default_block: object,
    ) -> NativeIRHandle:
        """生成可继续添加 case 的 switch terminator。"""

        return self.native_call_handle(
            "lljit_cy_ir_builder_switch",
            native_ir_pointer(builder),
            native_ir_pointer(value),
            native_ir_pointer(default_block),
            kind="value",
            class_names=("SwitchInst", "Instruction", "Value"),
            supports_add_case=True,
        )

    def switch_add_case(
        self,
        switch: NativeIRHandle,
        value: NativeIRHandle,
        block: NativeIRHandle,
    ) -> None:
        """向 switch handle 添加一个 case。"""

        self.native_call_status(
            "lljit_cy_ir_switch_add_case",
            native_ir_pointer(switch),
            native_ir_pointer(value),
            native_ir_pointer(block),
        )

    def _terminator(
        self,
        symbol: NativeIRSymbol,
        builder: object,
        *arguments: object,
    ) -> NativeIRHandle:
        return self.native_call_handle(
            symbol,
            native_ir_pointer(builder),
            *arguments,
            kind="value",
            class_names=("Instruction", "Value"),
        )
