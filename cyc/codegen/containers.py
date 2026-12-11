"""LLVM lowering dispatcher for builtin container runtime calls."""

from __future__ import annotations

from typing import ClassVar, cast

from cyc.codegen.callable_storage_meta import with_projected_callable_storage_fields
from cyc.codegen.container_cleanup_contracts import (
    optional_container_cleanup_metadata,
    required_cleanup_operand,
)
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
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
from cyc.mir.cleanup_models import (
    ArrayCleanupPayload,
    TupleCleanupPayload,
    VariantCleanupPayload,
)
from cyc.mir.ir import MirInstr, Opcode

__all__: list[str] = ["ContainerCodegenMixin"]


# Host composing the facade is provided by the composition root.
class ContainerCodegenMixin(  # pyright: ignore[reportImplicitAbstractClass]
    ContainerRuntimeUtilsMixin,
    ListContainerCodegenMixin,
    DictContainerCodegenMixin,
    SetContainerCodegenMixin,
):
    """Dispatch list/dict/set runtime-backed MIR opcodes."""

    _CONTAINER_OPS: ClassVar[set[Opcode]] = (
        ListContainerCodegenMixin._LIST_CONTAINER_OPS
        | DictContainerCodegenMixin._DICT_CONTAINER_OPS
        | SetContainerCodegenMixin._SET_CONTAINER_OPS
        | {Opcode.CONTAINER_FREE, Opcode.CONTAINER_FREE_SLOT, Opcode.AGGREGATE_FREE_SLOT}
    )

    def _emit_container_instr(self, instr: MirInstr) -> bool:
        """Dispatch a container MIR instruction."""

        if instr.opcode not in self._CONTAINER_OPS:
            return False

        meta: dict[str, object] = (
            cast(dict[str, object], instr.rhs.value)
            if instr.rhs is not None and isinstance(instr.rhs.value, dict)
            else {}
        )
        meta = with_projected_callable_storage_fields(meta)
        if instr.opcode == Opcode.AGGREGATE_FREE_SLOT:
            host = cast(ContainerCleanupHost, cast(object, self))
            payload = cast(
                TupleCleanupPayload | ArrayCleanupPayload | VariantCleanupPayload,
                cast(object, meta),
            )
            wrapper = host._aggregate_dtor_from_payload(payload)
            address = host._aggregate_cleanup_address(required_cleanup_operand(instr.lhs))
            _ = host._call(wrapper, [address])
            return True
        if instr.opcode == Opcode.CONTAINER_FREE_SLOT:
            cast(ContainerCleanupHost, cast(object, self))._emit_container_free_slot(
                required_cleanup_operand(instr.lhs),
                optional_container_cleanup_metadata(meta),
            )
            return True
        if instr.opcode == Opcode.CONTAINER_FREE:
            cast(ContainerCleanupHost, cast(object, self))._emit_container_free(
                required_cleanup_operand(instr.lhs),
                optional_container_cleanup_metadata(meta),
            )
            return True
        return (
            cast(ListContainerHost, cast(object, self))._emit_list_container_instr(
                instr,
                cast(ListContainerMetadata, cast(object, meta)),
            )
            or cast(DictContainerHost, cast(object, self))._emit_dict_container_instr(
                instr,
                cast(DictContainerMetadata, cast(object, meta)),
            )
            or cast(SetContainerHost, cast(object, self))._emit_set_container_instr(
                instr,
                cast(SetContainerMetadata, cast(object, meta)),
            )
        )
