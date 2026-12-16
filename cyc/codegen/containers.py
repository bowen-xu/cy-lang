"""LLVM lowering dispatcher for aggregate cleanup and value-boundary helpers."""

from __future__ import annotations

from typing import ClassVar, cast

from cyc.codegen.callable_storage_meta import with_projected_callable_storage_fields
from cyc.codegen.container_cleanup_contracts import required_cleanup_operand
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_utils import ContainerRuntimeUtilsMixin
from cyc.codegen.value_boundary_retain import ValueBoundaryRetainMixin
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
    ValueBoundaryRetainMixin,
):
    """Dispatch aggregate cleanup instructions and provide value-boundary retain helpers."""

    _CONTAINER_OPS: ClassVar[set[Opcode]] = {Opcode.AGGREGATE_FREE_SLOT}

    def _emit_container_instr(self, instr: MirInstr) -> bool:
        """Dispatch an aggregate cleanup MIR instruction."""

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
        return False
