"""MIR lowering for aggregate value returns and function exit cleanup."""

from __future__ import annotations

from dataclasses import dataclass

from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.lower_contract import (
    ReturnCopyPayload,
    VariantReturnCopyPayload,
    mir_function_return_callable_storage_abi,
    required_mir_function_return_type,
)
from cyc.mir.lower_host import LoweringHost

__all__: list[str] = [
    "AggregateReturnLoweringMixin",
    "AggregateReturnLoweringOrchestrator",
]


@dataclass(slots=True)
class AggregateReturnLoweringOrchestrator:
    """Own tuple and variant return values as well as return-path cleanup."""

    host: LoweringHost

    def prepare_tuple_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Move an owned tuple environment, or copy all representable member ABI metadata for borrowed values."""

        return_type = required_mir_function_return_type(mir_function)
        return_storage_abi = value.callable_storage_abi or (
            mir_function_return_callable_storage_abi(mir_function)
        )
        if value.consume_tuple_environment_ownership():
            self.host._emit_dynamic_cleanup_deactivate_for_alloc(value)
            return value

        copied_value = mir_function.new_var("tuple_ret")
        copied_value.type = return_type
        self.host._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        self.host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.TUPLE_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value=ReturnCopyPayload(
                        value_type=return_type,
                        callable_storage_abi=return_storage_abi,
                    ).as_metadata(),
                ),
            )
        )
        return copied_value

    def prepare_variant_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Move an owned variant, or copy the active member and recursive ABI metadata for borrowed values."""

        host = self.host
        if value.owns_cleanup_resource("variant"):
            value.mark_cleanup_ownership_moved("variant")
            host._emit_dynamic_cleanup_deactivate_for_alloc(value)
            return value

        return_type = required_mir_function_return_type(mir_function)
        return_storage_abi = value.callable_storage_abi or (
            mir_function_return_callable_storage_abi(mir_function)
        )
        copied_value = mir_function.new_var("variant_ret")
        copied_value.type = return_type
        host._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        if return_storage_abi is not None:
            host._apply_projected_callable_storage_metadata(
                copied_value,
                return_type,
                {"callable_storage_abi": return_storage_abi},
            )
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value=VariantReturnCopyPayload(
                        variant_type=return_type,
                        callable_storage_abi=return_storage_abi,
                    ).as_metadata(),
                ),
            )
        )
        return copied_value

    def emit_return_exit_cleanups(
        self,
        *,
        moved_class_temp: MirVar | None = None,
    ) -> bool:
        """Execute pre-return cleanup in ABI order and report whether the current path can still emit RET."""

        host = self.host
        # 1. finally can override the return via return/raise; do not continue on the current path if overridden.
        # If the return value is a directly constructed anonymous class temporary, it is not marked moved yet, so a finally override still frees it.
        host._emit_active_finally_bodies()
        if host._current_block.terminator is not None:
            return False

        # 2. Once confirmed the path still returns, transfer ownership of any direct-return class temporary and clean up remaining locals.
        if moved_class_temp is not None:
            moved_class_temp.mark_cleanup_ownership_moved("class")
            host._emit_dynamic_cleanup_deactivate_for_alloc(moved_class_temp)
        host._emit_active_zero_cost_end_catch()
        host._emit_active_caught_exception_payload_cleanup()
        host._emit_function_exit_cleanups()
        return True


class AggregateReturnLoweringMixin:
    """Compatibility facade delegating to the aggregate return ownership collaborator."""

    def _prepare_tuple_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        return AggregateReturnLoweringOrchestrator(self).prepare_tuple_value(
            value,
            mir_function,
        )

    def _prepare_variant_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        return AggregateReturnLoweringOrchestrator(self).prepare_variant_value(
            value,
            mir_function,
        )

    def _emit_return_exit_cleanups(
        self: LoweringHost,
        *,
        moved_class_temp: MirVar | None = None,
    ) -> bool:
        return AggregateReturnLoweringOrchestrator(self).emit_return_exit_cleanups(
            moved_class_temp=moved_class_temp
        )
