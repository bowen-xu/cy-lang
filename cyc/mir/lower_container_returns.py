"""MIR lowering for callable and container return values."""

from __future__ import annotations

from dataclasses import dataclass

from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.lower_contract import (
    ReturnCopyPayload,
    mir_function_return_callable_storage_abi,
    required_mir_function_return_type,
)
from cyc.mir.lower_host import LoweringHost

__all__: list[str] = [
    "ContainerReturnLoweringMixin",
    "ContainerReturnLoweringOrchestrator",
]


@dataclass(slots=True)
class ContainerReturnLoweringOrchestrator:
    """Own copy/move semantics for callable, list, dict, and set return values."""

    host: LoweringHost

    def prepare_callable_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Move an owned callable environment, or copy the environment before returning for borrowed values."""

        host = self.host
        if value.consume_callable_environment_ownership():
            host._emit_dynamic_cleanup_deactivate_for_alloc(value)
            return value

        copied_value = mir_function.new_var("callable_ret")
        return_type = required_mir_function_return_type(mir_function)
        copied_value.type = return_type
        host._copy_callable_storage_abi(copied_value, value)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CALLABLE_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value=ReturnCopyPayload(
                        value_type=return_type,
                        callable_storage_abi=value.callable_storage_abi,
                        callable_metadata={},
                    ).as_metadata(),
                ),
            )
        )
        return copied_value

    def prepare_list_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Move an owned list, or copy storage and element ABI metadata for borrowed values."""

        host = self.host
        if value.owns_cleanup_resource("list"):
            value.mark_cleanup_ownership_moved("list")
            host._emit_dynamic_cleanup_deactivate_for_alloc(value)
            return value

        return_type = required_mir_function_return_type(mir_function)
        return_storage_abi = (
            value.callable_storage_abi
            or mir_function_return_callable_storage_abi(mir_function)
        )
        return_metadata = host._project_list_element_callable_metadata(
            value,
            return_storage_abi,
        )
        copied_value = mir_function.new_var("list_ret")
        copied_value.type = return_type
        host._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        host._apply_projected_callable_storage_metadata(
            copied_value,
            return_type,
            return_metadata,
        )
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LIST_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value=ReturnCopyPayload(
                        value_type=return_type,
                        callable_storage_abi=return_storage_abi,
                        callable_metadata=return_metadata,
                    ).as_metadata(),
                ),
            )
        )
        return copied_value

    def prepare_dict_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Move an owned dict, or copy storage and value ABI metadata for borrowed values."""

        host = self.host
        if value.owns_cleanup_resource("dict"):
            value.mark_cleanup_ownership_moved("dict")
            host._emit_dynamic_cleanup_deactivate_for_alloc(value)
            return value

        return_type = required_mir_function_return_type(mir_function)
        return_storage_abi = (
            value.callable_storage_abi
            or mir_function_return_callable_storage_abi(mir_function)
        )
        return_metadata = host._project_dict_value_callable_metadata(
            value,
            return_storage_abi,
        )
        copied_value = mir_function.new_var("dict_ret")
        copied_value.type = return_type
        host._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        host._apply_projected_callable_storage_metadata(
            copied_value,
            return_type,
            return_metadata,
        )
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DICT_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value=ReturnCopyPayload(
                        value_type=return_type,
                        callable_storage_abi=return_storage_abi,
                        callable_metadata=return_metadata,
                    ).as_metadata(),
                ),
            )
        )
        return copied_value

    def prepare_set_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Move an owned set, or copy storage and element ABI metadata for borrowed values."""

        host = self.host
        if value.owns_cleanup_resource("set"):
            value.mark_cleanup_ownership_moved("set")
            host._emit_dynamic_cleanup_deactivate_for_alloc(value)
            return value

        return_type = required_mir_function_return_type(mir_function)
        return_storage_abi = (
            value.callable_storage_abi
            or mir_function_return_callable_storage_abi(mir_function)
        )
        return_metadata = host._project_set_element_callable_metadata(
            value,
            return_storage_abi,
        )
        copied_value = mir_function.new_var("set_ret")
        copied_value.type = return_type
        host._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        host._apply_projected_callable_storage_metadata(
            copied_value,
            return_type,
            return_metadata,
        )
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.SET_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value=ReturnCopyPayload(
                        value_type=return_type,
                        callable_storage_abi=return_storage_abi,
                        callable_metadata=return_metadata,
                    ).as_metadata(),
                ),
            )
        )
        return copied_value


class ContainerReturnLoweringMixin:
    """Compatibility facade delegating to the container return ownership collaborator."""

    def _prepare_callable_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        return ContainerReturnLoweringOrchestrator(self).prepare_callable_value(
            value,
            mir_function,
        )

    def _prepare_list_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        return ContainerReturnLoweringOrchestrator(self).prepare_list_value(
            value,
            mir_function,
        )

    def _prepare_dict_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        return ContainerReturnLoweringOrchestrator(self).prepare_dict_value(
            value,
            mir_function,
        )

    def _prepare_set_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        return ContainerReturnLoweringOrchestrator(self).prepare_set_value(
            value,
            mir_function,
        )
