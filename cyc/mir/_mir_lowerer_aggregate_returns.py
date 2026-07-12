"""MirLowerer 的 aggregate_returns 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.lower import (
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    project_callable_storage_fields_for_abi,
)


class _MirLowererAggregateReturns:
    """封装 MIR lowering 的 aggregate_returns 阶段。"""

    def _prepare_tuple_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 tuple 环境；借用值则复制全部可表示的成员 ABI metadata。"""

        return_storage_abi = (
            value.callable_storage_abi or mir_function.return_callable_storage_abi
        )
        return_metadata = project_callable_storage_fields_for_abi(return_storage_abi)
        tuple_elem_callable_abis = (
            value.tuple_elem_callable_abis
            or mir_function.return_tuple_elem_callable_abis
            or return_metadata.get("tuple_elem_callable_abis")
        )
        tuple_elem_list_elem_callable_abis = (
            value.tuple_elem_list_elem_callable_abis
            or return_metadata.get("tuple_elem_list_elem_callable_abis")
        )
        tuple_elem_tuple_elem_callable_abis = (
            value.tuple_elem_tuple_elem_callable_abis
            or return_metadata.get("tuple_elem_tuple_elem_callable_abis")
        )
        tuple_elem_dict_value_callable_abis = (
            value.tuple_elem_dict_value_callable_abis
            or return_metadata.get("tuple_elem_dict_value_callable_abis")
        )
        if bool(getattr(value, "_tuple_env_owned", False)):
            value._tuple_env_moved = True
            return value

        copied_value = mir_function.new_var("tuple_ret")
        copied_value.type = mir_function.return_type
        self._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        copied_value.tuple_elem_callable_abis = tuple_elem_callable_abis
        copied_value.tuple_elem_list_elem_callable_abis = tuple_elem_list_elem_callable_abis
        copied_value.tuple_elem_tuple_elem_callable_abis = tuple_elem_tuple_elem_callable_abis
        copied_value.tuple_elem_dict_value_callable_abis = tuple_elem_dict_value_callable_abis
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.TUPLE_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "type": mir_function.return_type,
                        "callable_storage_abi": return_storage_abi,
                        "tuple_elem_callable_abis": tuple_elem_callable_abis,
                        "tuple_elem_list_elem_callable_abis": (
                            tuple_elem_list_elem_callable_abis
                        ),
                        "tuple_elem_tuple_elem_callable_abis": (
                            tuple_elem_tuple_elem_callable_abis
                        ),
                        "tuple_elem_dict_value_callable_abis": (
                            tuple_elem_dict_value_callable_abis
                        ),
                    },
                ),
            )
        )
        return copied_value

    def _prepare_variant_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 variant；借用值则复制 active member 与递归 ABI metadata。"""

        if bool(getattr(value, "_variant_owned", False)):
            value._variant_moved = True
            return value

        return_storage_abi = (
            value.callable_storage_abi or mir_function.return_callable_storage_abi
        )
        return_metadata = project_callable_storage_fields_for_abi(return_storage_abi)
        copied_value = mir_function.new_var("variant_ret")
        copied_value.type = mir_function.return_type
        self._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        self._apply_projected_callable_storage_metadata(
            copied_value,
            mir_function.return_type,
            return_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": mir_function.return_type,
                        "callable_storage_abi": return_storage_abi,
                        **return_metadata,
                    },
                ),
            )
        )
        return copied_value

    def _emit_return_exit_cleanups(self) -> bool:
        """按 ABI 顺序执行 return 前清理，并报告当前路径是否仍可发出 RET。"""

        # 1. finally 可以用 return/raise 覆盖原 return；覆盖后不得继续当前路径。
        self._emit_active_finally_bodies()
        if self._current_block.terminator is not None:
            return False

        # 2. 确认路径仍返回后，再结束 catch 并按所有权顺序清理 payload 与局部值。
        self._emit_active_zero_cost_end_catch()
        self._emit_active_caught_exception_payload_cleanup()
        self._emit_function_exit_cleanups()
        return True
