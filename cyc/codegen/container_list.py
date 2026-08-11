"""组合 list runtime lowering 的公开 facade。"""

from __future__ import annotations

from typing import ClassVar

from cyc.codegen.list_container_clone_loop import ListContainerCloneLoopMixin
from cyc.codegen.list_container_copy_loops import ListContainerCopyLoopsMixin
from cyc.codegen.list_container_instruction_dispatch import (
    ListContainerInstructionDispatchMixin,
)
from cyc.codegen.list_container_list_retain import ListContainerListRetainMixin
from cyc.codegen.list_container_metadata_and_types import (
    ListContainerMetadataAndTypesMixin,
)
from cyc.codegen.list_container_value_retain import ListContainerValueRetainMixin
from cyc.mir.ir import Opcode

__all__: list[str] = ["ListContainerCodegenMixin"]


class ListContainerCodegenMixin(
    ListContainerInstructionDispatchMixin,
    ListContainerMetadataAndTypesMixin,
    ListContainerValueRetainMixin,
    ListContainerListRetainMixin,
    ListContainerCopyLoopsMixin,
    ListContainerCloneLoopMixin,
):
    """组合 list/array 指令、metadata、retain、copy 与循环生成。"""

    _LIST_CONTAINER_OPS: ClassVar[set[Opcode]] = {
        Opcode.LIST_NEW,
        Opcode.LIST_COPY,
        Opcode.LIST_APPEND,
        Opcode.LIST_GET_ADDR,
        Opcode.LIST_LEN,
        Opcode.LIST_CONCAT,
        Opcode.LIST_SLICE,
        Opcode.LIST_SET_SLICE,
    }
