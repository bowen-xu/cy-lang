"""Initialize function codegen state and lower MIR basic blocks."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.codegen.function_codegen_contracts import (
    FunctionIRFunctionLike,
    FunctionIRValueLike,
    function_landing_blocks,
    mir_variable_type,
)
from cyc.codegen.function_codegen_host import FunctionCodegenHost
from cyc.hir.nodes import HirType
from cyc.mir.eh import MirExceptionSlot, MirLandingPad
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr

__all__: list[str] = ["FunctionCodegenBodyMixin"]

type _LandingBlocks = dict[str, MirLandingPad]
type _Function = MirFunction | None

class FunctionCodegenBodyMixin:
    """Initialize per-function state and emit backend IR in MIR block order."""

    if TYPE_CHECKING:

        @property
        def _var_cache(self) -> dict[str, object]: ...

        @_var_cache.setter
        def _var_cache(self, _value: dict[str, object]) -> None: ...

        @property
        def _mir_var_cache(self) -> dict[int, object]: ...

        @_mir_var_cache.setter
        def _mir_var_cache(self, _value: dict[int, object]) -> None: ...

        @property
        def _unsigned_values(self) -> set[str]: ...

        @_unsigned_values.setter
        def _unsigned_values(self, _value: set[str]) -> None: ...

        @property
        def _known_nonnull_values(self) -> set[object]: ...

        @_known_nonnull_values.setter
        def _known_nonnull_values(self, _value: set[object]) -> None: ...

        @property
        def _block_cache(self) -> dict[str, object]: ...

        @_block_cache.setter
        def _block_cache(self, _value: dict[str, object]) -> None: ...

        # Allocated at function entry, before the first block is translated.
        @property
        def _exception_slots(self) -> dict[MirExceptionSlot, FunctionIRValueLike]: ...

        @_exception_slots.setter
        def _exception_slots(
            self, _value: dict[MirExceptionSlot, FunctionIRValueLike]
        ) -> None: ...

    # These fields are initialized together at function entry.
    _current_landing_blocks: (  # pyright: ignore[reportUninitializedInstanceVariable]  # initialized
        _LandingBlocks
    )
    _current_mir_function: (  # pyright: ignore[reportUninitializedInstanceVariable]  # initialization
        _Function
    )

    def _generate_function(self: FunctionCodegenHost, function: MirFunction) -> None:
        """Translate a MIR function body into backend IR."""

        llvm_function = self._func_cache.get(function.name)
        if llvm_function is None:
            self._declare_function(function)
            llvm_function = self._func_cache.get(function.name)
        if llvm_function is None:
            return

        entry_block = self._append_basic_block(llvm_function, "entry")
        # Per-function state initialized on entry; cannot be created eagerly during mixin construction.
        self._builder: object = (  # pyright: ignore[reportUninitializedInstanceVariable]
            self._ir_builder_at(entry_block)
        )
        self._var_cache = {}
        self._mir_var_cache = {}
        self._unsigned_values = set()
        self._known_nonnull_values = set()
        self._current_landing_blocks = (
            function_landing_blocks(function)
        )
        self._current_mir_function = function
        # The builder is still at the start of the entry block, where the slots belong.
        self._exception_slots = self._allocate_exception_slots(function)
        self._seed_function_globals()
        self._block_cache = {
            "entry": entry_block
        }

        arguments = self._function_args(llvm_function)
        for index, parameter in enumerate(function.params):
            argument = arguments[index]
            argument.name = parameter.name.lstrip("%")
            _ = self._bind_mir_var(parameter, argument)
            self._mark_unsigned(
                argument,
                cast(HirType | None, mir_variable_type(parameter)),
            )

        for label in function.blocks:
            if label != "entry":
                self._block_cache[label] = self._append_basic_block(
                    llvm_function,
                    label,
                )

        self._debug_begin_function(function, llvm_function, entry_block)
        for block in function.blocks.values():
            self._translate_block(cast(FunctionIRFunctionLike, llvm_function), block)

        self._debug_end_function(function)
        if not self._block_is_terminated(entry_block):
            self._builder = self._ir_builder_at(entry_block)
            _ = self._ret_void()

    def _translate_block(
        self: FunctionCodegenHost,
        llvm_function: FunctionIRFunctionLike,
        block: MirBasicBlock,
    ) -> None:
        """Translate the instructions and terminator of a MIR basic block."""

        _ = llvm_function
        llvm_block = self._block_cache.get(block.label)
        if llvm_block is None:
            return

        self._builder = self._ir_builder_at(llvm_block)
        current_function = self._current_mir_function
        landing_pad = self._current_landing_blocks.get(block.label)
        if landing_pad is not None and self._block_is_empty(llvm_block):
            if current_function is not None:
                self._debug_set_item_location(current_function, None)
            _ = self._emit_landing_pad(landing_pad)
        for instruction in block.instructions:
            if current_function is not None:
                self._debug_set_item_location(current_function, instruction)
            if self._translate_eh_instr(instruction):
                continue
            if not isinstance(instruction, MirInstr):
                raise TypeError(
                    "non-EH MIR instruction must use the ordinary MirInstr form"
                )
            self._translate_instr(instruction)
            if current_function is not None:
                self._debug_after_instruction(current_function, instruction)

        if block.terminator is not None:
            if current_function is not None:
                self._debug_set_item_location(current_function, block.terminator)
            self._translate_terminator(block.terminator)
