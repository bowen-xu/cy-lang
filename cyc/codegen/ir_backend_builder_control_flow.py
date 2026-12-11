"""LLVM IR builder control-flow contract."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendBuilderControlFlowProvider"]


@runtime_checkable
class IRBackendBuilderControlFlowProvider(Protocol):
    """Declare builder positioning, basic-block state, and control-flow emission capabilities."""

    def builder_at(self, block: object) -> object:
        """Create a builder positioned at a block."""

        ...

    def builder_position_at_end(self, builder: object, block: object) -> None:
        """Move the builder insertion point."""

        ...

    def builder_current_block(self, builder: object) -> object:
        """Return the builder's current block."""

        ...

    def builder_current_function(self, builder: object) -> object:
        """Return the builder's current function."""

        ...

    def block_is_terminated(self, block: object) -> bool:
        """Return whether the block has a terminator."""

        ...

    def block_is_empty(self, block: object) -> bool:
        """Return whether the block is empty."""

        ...

    def block_name(self, block: object) -> str:
        """Return the block name."""

        ...

    def builder_branch(self, builder: object, target_block: object) -> object:
        """Emit an unconditional branch."""

        ...

    def builder_conditional_branch(
        self,
        builder: object,
        condition: object,
        true_block: object,
        false_block: object,
    ) -> object:
        """Emit a conditional branch."""

        ...

    def builder_return(self, builder: object, value: object) -> object:
        """Emit a return with a value."""

        ...

    def builder_return_void(self, builder: object) -> object:
        """Emit a void return."""

        ...

    def builder_unreachable(self, builder: object) -> object:
        """Emit an unreachable instruction."""

        ...

    def builder_invoke(
        self,
        builder: object,
        function: object,
        arguments: Sequence[object],
        normal_block: object,
        unwind_block: object,
        name: str = "",
    ) -> object:
        """Emit an invoke instruction."""

        ...

    def builder_landingpad(
        self,
        builder: object,
        typ: object,
        name: str = "",
        cleanup: bool = False,
    ) -> object:
        """Emit a landingpad instruction."""

        ...

    def builder_resume(self, builder: object, value: object) -> object:
        """Emit a resume instruction."""

        ...

    def builder_switch(
        self, builder: object, value: object, default_block: object
    ) -> object:
        """Emit a switch instruction."""

        ...
