"""初始化 function codegen 状态并翻译 MIR basic blocks。"""

from __future__ import annotations

from typing import cast

from cyc.codegen.function_codegen_contracts import (
    FunctionIRFunctionLike,
    function_landing_blocks,
    mir_variable_type,
)
from cyc.codegen.function_codegen_host import FunctionCodegenHost
from cyc.hir.nodes import HirType
from cyc.mir.eh import MirLandingPad
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr

__all__: list[str] = ["FunctionCodegenBodyMixin"]

type _LandingBlocks = dict[str, MirLandingPad]
type _Function = MirFunction | None
type _Cache = dict[str, object]
type _M = dict[int, object]
type _S = set[str]


class FunctionCodegenBodyMixin:
    """建立逐 function 状态并按 MIR block 顺序生成 backend IR。"""

    # 这些字段由 function entry 统一初始化。
    _current_landing_blocks: (  # pyright: ignore[reportUninitializedInstanceVariable]  # 初始化
        _LandingBlocks
    )
    _current_mir_function: (  # pyright: ignore[reportUninitializedInstanceVariable]  # 初始化
        _Function
    )

    def _generate_function(self: FunctionCodegenHost, function: MirFunction) -> None:
        """把一个 MIR function body 翻译为 backend IR。"""

        llvm_function = self._func_cache.get(function.name)
        if llvm_function is None:
            self._declare_function(function)
            llvm_function = self._func_cache.get(function.name)
        if llvm_function is None:
            return

        entry_block = self._append_basic_block(llvm_function, "entry")
        # 这些逐 function 状态由 entry 初始化，不能在 mixin 构造时提前创建。
        self._builder: object = (  # pyright: ignore[reportUninitializedInstanceVariable]
            self._ir_builder_at(entry_block)
        )
        self._var_cache: _Cache = {}  # pyright: ignore[reportUninitializedInstanceVariable]  # 初始化
        self._mir_var_cache: _M = {}  # pyright: ignore[reportUninitializedInstanceVariable]  # 初始化
        self._unsigned_values: _S = (  # pyright: ignore[reportUninitializedInstanceVariable]  # 初始化
            set()
        )
        self._current_landing_blocks = (
            function_landing_blocks(function)
        )
        self._current_mir_function = function
        self._seed_function_globals()
        self._block_cache: _Cache = {  # pyright: ignore[reportUninitializedInstanceVariable]  # 初始化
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

        for block in function.blocks.values():
            self._translate_block(cast(FunctionIRFunctionLike, llvm_function), block)

        if not self._block_is_terminated(entry_block):
            self._builder = self._ir_builder_at(entry_block)
            _ = self._ret_void()

    def _translate_block(
        self: FunctionCodegenHost,
        llvm_function: FunctionIRFunctionLike,
        block: MirBasicBlock,
    ) -> None:
        """翻译一个 MIR basic block 的指令与 terminator。"""

        _ = llvm_function
        llvm_block = self._block_cache.get(block.label)
        if llvm_block is None:
            return

        self._builder = self._ir_builder_at(llvm_block)
        landing_pad = self._current_landing_blocks.get(block.label)
        if landing_pad is not None and self._block_is_empty(llvm_block):
            _ = self._emit_landing_pad(landing_pad)
        for instruction in block.instructions:
            if self._translate_eh_instr(instruction):
                continue
            if not isinstance(instruction, MirInstr):
                raise TypeError(
                    "non-EH MIR instruction must use the ordinary MirInstr form"
                )
            self._translate_instr(instruction)

        if block.terminator is not None:
            self._translate_terminator(block.terminator)
