"""callable 与容器返回值的 MIR lowering。"""

from __future__ import annotations

from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.lower_contract import (
    ReturnCopyPayload,
    mir_function_return_callable_storage_abi,
    required_mir_function_return_type,
)
from cyc.mir.lower_host import LoweringHost

__all__: list[str] = ["ContainerReturnLoweringMixin"]


class ContainerReturnLoweringMixin:
    """降低 callable、list、dict 与 set 返回值的 copy/move 语义。"""

    def _prepare_callable_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 callable 环境；借用值则复制环境后再返回。"""

        if value.consume_callable_environment_ownership():
            return value

        copied_value = mir_function.new_var("callable_ret")
        return_type = required_mir_function_return_type(mir_function)
        copied_value.type = return_type
        self._copy_callable_storage_abi(copied_value, value)
        self._current_block.instructions.append(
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

    def _prepare_list_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 list；借用值则复制 storage 与元素 ABI metadata。"""

        if value.owns_cleanup_resource("list"):
            value.mark_cleanup_ownership_moved("list")
            return value

        return_type = required_mir_function_return_type(mir_function)
        return_storage_abi = (
            value.callable_storage_abi
            or mir_function_return_callable_storage_abi(mir_function)
        )
        return_metadata = self._project_list_element_callable_metadata(
            value,
            return_storage_abi,
        )
        copied_value = mir_function.new_var("list_ret")
        copied_value.type = return_type
        self._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        self._apply_projected_callable_storage_metadata(
            copied_value,
            return_type,
            return_metadata,
        )
        self._current_block.instructions.append(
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

    def _prepare_dict_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 dict；借用值则复制 storage 与 value ABI metadata。"""

        if value.owns_cleanup_resource("dict"):
            value.mark_cleanup_ownership_moved("dict")
            return value

        return_type = required_mir_function_return_type(mir_function)
        return_storage_abi = (
            value.callable_storage_abi
            or mir_function_return_callable_storage_abi(mir_function)
        )
        return_metadata = self._project_dict_value_callable_metadata(
            value,
            return_storage_abi,
        )
        copied_value = mir_function.new_var("dict_ret")
        copied_value.type = return_type
        self._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        self._apply_projected_callable_storage_metadata(
            copied_value,
            return_type,
            return_metadata,
        )
        self._current_block.instructions.append(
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

    def _prepare_set_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 set；借用值则复制 storage 与元素 ABI metadata。"""

        if value.owns_cleanup_resource("set"):
            value.mark_cleanup_ownership_moved("set")
            return value

        return_type = required_mir_function_return_type(mir_function)
        return_storage_abi = (
            value.callable_storage_abi
            or mir_function_return_callable_storage_abi(mir_function)
        )
        return_metadata = self._project_set_element_callable_metadata(
            value,
            return_storage_abi,
        )
        copied_value = mir_function.new_var("set_ret")
        copied_value.type = return_type
        self._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        self._apply_projected_callable_storage_metadata(
            copied_value,
            return_type,
            return_metadata,
        )
        self._current_block.instructions.append(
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
