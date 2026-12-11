"""Implement basic block and control-flow responsibilities for the native IR provider."""

from __future__ import annotations

from cyc.codegen.native_ir_provider_contracts import NativeIRSymbol
from cyc.codegen.native_ir_provider_handles import (
    NativeIRHandle,
    native_ir_pointer,
)
from cyc.codegen.native_ir_provider_host import NativeIRProviderHost

__all__: list[str] = ["NativeIRProviderControlFlowMixin"]


class NativeIRProviderControlFlowMixin(NativeIRProviderHost):
    """Provide block, builder insertion point, and terminator capabilities."""

    def append_basic_block(self, function: object, name: str) -> NativeIRHandle:
        """Append a basic block to a function."""

        return self.native_call_handle(
            "lljit_cy_ir_append_basic_block",
            native_ir_pointer(function),
            name.encode("utf-8"),
            kind="block",
            class_names=("BasicBlock",),
        )

    def block_is_terminated(self, block: object) -> bool:
        """Return whether the block already has a terminator."""

        return bool(
            self.native_call_u64(
                "lljit_cy_ir_block_is_terminated",
                native_ir_pointer(block),
            )
        )

    def block_is_empty(self, block: object) -> bool:
        """Return whether the block has no instructions."""

        return bool(
            self.native_call_u64(
                "lljit_cy_ir_block_is_empty",
                native_ir_pointer(block),
            )
        )

    def block_name(self, block: object) -> str:
        """Return the block name."""

        return self.native_call_string(
            "lljit_cy_ir_block_name", native_ir_pointer(block)
        )

    def builder_at(self, block: object) -> NativeIRHandle:
        """Create an IR builder positioned at the specified block."""

        return self.native_call_handle(
            "lljit_cy_ir_builder_at",
            native_ir_pointer(block),
            kind="builder",
            class_names=("IRBuilder",),
        )

    def builder_position_at_end(self, builder: object, block: object) -> None:
        """Move the builder insertion point to the end of the block."""

        self.native_call_status(
            "lljit_cy_ir_builder_position_at_end",
            native_ir_pointer(builder),
            native_ir_pointer(block),
        )

    def builder_current_block(self, builder: object) -> NativeIRHandle:
        """Return the builder's current block."""

        return self.native_call_handle(
            "lljit_cy_ir_builder_current_block",
            native_ir_pointer(builder),
            kind="block",
            class_names=("BasicBlock",),
        )

    def builder_current_function(self, builder: object) -> NativeIRHandle:
        """Return the builder's current function."""

        return self.native_call_handle(
            "lljit_cy_ir_builder_current_function",
            native_ir_pointer(builder),
            kind="value",
            class_names=("Function", "Value"),
        )

    def builder_return(self, builder: object, value: object) -> NativeIRHandle:
        """Emit a return terminator with a return value."""

        return self._terminator(
            "lljit_cy_ir_builder_return",
            builder,
            native_ir_pointer(value),
        )

    def builder_return_void(self, builder: object) -> NativeIRHandle:
        """Emit a void return terminator."""

        return self._terminator("lljit_cy_ir_builder_return_void", builder)

    def builder_unreachable(self, builder: object) -> NativeIRHandle:
        """Emit an unreachable terminator."""

        return self._terminator("lljit_cy_ir_builder_unreachable", builder)

    def builder_branch(self, builder: object, target_block: object) -> NativeIRHandle:
        """Emit an unconditional branch."""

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
        """Emit a conditional branch."""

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
        """Emit a switch terminator to which cases can be added."""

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
        """Add a case to the switch handle."""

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
