"""LLVM lowering dispatcher for builtin container runtime calls."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Protocol, cast

from cyc.codegen.callable_storage_meta import with_projected_callable_storage_fields
from cyc.codegen.container_dict import DictContainerCodegenMixin
from cyc.codegen.container_list import ListContainerCodegenMixin
from cyc.codegen.container_set import SetContainerCodegenMixin
from cyc.codegen.container_utils import ContainerRuntimeUtilsMixin
from cyc.codegen.dict_container_contracts import DictContainerMetadata
from cyc.codegen.dict_container_host import DictContainerHost
from cyc.codegen.list_container_contracts import ListContainerMetadata
from cyc.codegen.list_container_host import ListContainerHost
from cyc.codegen.set_container_contracts import SetContainerMetadata
from cyc.codegen.set_container_host import SetContainerHost
from cyc.mir.ir import MirInstr, Opcode

if TYPE_CHECKING:

    class _ContainerCodegenHost(
        ListContainerHost,
        DictContainerHost,
        SetContainerHost,
        Protocol,
    ):
        """声明 container dispatcher 跨 list/dict/set 的最小组合宿主。"""

        _CONTAINER_OPS: ClassVar[set[Opcode]]

        def _emit_container_free(self, operand: object, metadata: object) -> None: ...

else:
    _ContainerCodegenHost = object

__all__: list[str] = ["ContainerCodegenMixin"]


class ContainerCodegenMixin(
    ContainerRuntimeUtilsMixin,
    ListContainerCodegenMixin,
    DictContainerCodegenMixin,
    SetContainerCodegenMixin,
):
    """Dispatch list/dict/set runtime-backed MIR opcodes."""

    _CONTAINER_OPS = (
        ListContainerCodegenMixin._LIST_CONTAINER_OPS
        | DictContainerCodegenMixin._DICT_CONTAINER_OPS
        | SetContainerCodegenMixin._SET_CONTAINER_OPS
        | {Opcode.CONTAINER_FREE}
    )

    def _emit_container_instr(self: _ContainerCodegenHost, instr: MirInstr) -> bool:
        """派发一个 container MIR instruction。"""

        if instr.opcode not in self._CONTAINER_OPS:
            return False

        meta = (
            instr.rhs.value
            if instr.rhs is not None and isinstance(instr.rhs.value, dict)
            else {}
        )
        meta = with_projected_callable_storage_fields(meta)
        if instr.opcode == Opcode.CONTAINER_FREE:
            self._emit_container_free(instr.lhs, meta)
            return True
        return (
            self._emit_list_container_instr(
                instr,
                cast(ListContainerMetadata, cast(object, meta)),
            )
            or self._emit_dict_container_instr(
                instr,
                cast(DictContainerMetadata, cast(object, meta)),
            )
            or self._emit_set_container_instr(
                instr,
                cast(SetContainerMetadata, cast(object, meta)),
            )
        )
