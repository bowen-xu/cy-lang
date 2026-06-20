"""LLVM lowering dispatcher for builtin container runtime calls."""

from __future__ import annotations

from cyc.codegen.container_dict import DictContainerCodegenMixin
from cyc.codegen.container_list import ListContainerCodegenMixin
from cyc.codegen.container_set import SetContainerCodegenMixin
from cyc.codegen.container_utils import ContainerRuntimeUtilsMixin
from cyc.codegen.callable_storage_meta import with_projected_callable_storage_fields
from cyc.mir.ir import Opcode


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

    def _emit_container_instr(self, instr) -> bool:
        if instr.opcode not in self._CONTAINER_OPS:
            return False

        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        meta = with_projected_callable_storage_fields(meta)
        if instr.opcode == Opcode.CONTAINER_FREE:
            self._emit_container_free(instr.lhs, meta)
            return True
        return (
            self._emit_list_container_instr(instr, meta)
            or self._emit_dict_container_instr(instr, meta)
            or self._emit_set_container_instr(instr, meta)
        )
