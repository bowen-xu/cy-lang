"""Public facade composing list runtime lowering."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from cyc.codegen.list_container_clone_loop import ListContainerCloneLoopMixin
from cyc.codegen.list_container_copy_loops import ListContainerCopyLoopsMixin
from cyc.codegen.list_container_host import ListContainerHost
from cyc.codegen.list_container_instruction_dispatch import (
    ListContainerInstructionDispatchMixin,
)
from cyc.codegen.list_container_list_retain import ListContainerListRetainMixin
from cyc.codegen.list_container_metadata_and_types import (
    ListContainerMetadataAndTypesMixin,
)
from cyc.codegen.list_container_value_retain import ListContainerValueRetainMixin
from cyc.mir.ir import Opcode

if TYPE_CHECKING:
    class _ListContainerHostBase:
        pass
else:
    _ListContainerHostBase = ListContainerHost

__all__: list[str] = ["ListContainerCodegenMixin"]


class ListContainerCodegenMixin(
    ListContainerInstructionDispatchMixin,
    ListContainerMetadataAndTypesMixin,
    ListContainerValueRetainMixin,
    ListContainerListRetainMixin,
    ListContainerCopyLoopsMixin,
    ListContainerCloneLoopMixin,
    _ListContainerHostBase,
):
    """Compose list/array instructions, metadata, retain, copy, and loop emission."""

    _LIST_CONTAINER_OPS: ClassVar[set[Opcode]] = {
        Opcode.LIST_NEW,
        Opcode.LIST_COPY,
        Opcode.LIST_APPEND,
        Opcode.LIST_GET_ADDR,
        Opcode.LIST_LEN,
        Opcode.LIST_CONCAT,
        Opcode.LIST_SLICE,
        Opcode.LIST_SET_SLICE,
        Opcode.LIST_ELEM_BEGIN_DESTROY,
        Opcode.LIST_ELEM_SET_INITIALIZED,
    }
