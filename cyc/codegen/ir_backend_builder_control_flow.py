"""LLVM IR builder control-flow contract."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendBuilderControlFlowProvider"]


@runtime_checkable
class IRBackendBuilderControlFlowProvider(Protocol):
    """声明 builder 定位、basic-block 状态与控制流发射能力。"""

    def builder_at(self, block: object) -> object:
        """创建定位到 block 的 builder。"""

        ...

    def builder_position_at_end(self, builder: object, block: object) -> None:
        """移动 builder insertion point。"""

        ...

    def builder_current_block(self, builder: object) -> object:
        """返回 builder 当前 block。"""

        ...

    def builder_current_function(self, builder: object) -> object:
        """返回 builder 当前 function。"""

        ...

    def block_is_terminated(self, block: object) -> bool:
        """返回 block 是否已有 terminator。"""

        ...

    def block_is_empty(self, block: object) -> bool:
        """返回 block 是否为空。"""

        ...

    def block_name(self, block: object) -> str:
        """返回 block 名称。"""

        ...

    def builder_branch(self, builder: object, target_block: object) -> object:
        """生成无条件 branch。"""

        ...

    def builder_conditional_branch(
        self,
        builder: object,
        condition: object,
        true_block: object,
        false_block: object,
    ) -> object:
        """生成条件 branch。"""

        ...

    def builder_return(self, builder: object, value: object) -> object:
        """生成带值 return。"""

        ...

    def builder_return_void(self, builder: object) -> object:
        """生成 void return。"""

        ...

    def builder_unreachable(self, builder: object) -> object:
        """生成 unreachable。"""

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
        """生成 invoke。"""

        ...

    def builder_landingpad(
        self,
        builder: object,
        typ: object,
        name: str = "",
        cleanup: bool = False,
    ) -> object:
        """生成 landingpad。"""

        ...

    def builder_resume(self, builder: object, value: object) -> object:
        """生成 resume。"""

        ...

    def builder_switch(
        self, builder: object, value: object, default_block: object
    ) -> object:
        """生成 switch。"""

        ...
