"""聚合值返回与函数退出 cleanup 的 MIR lowering。"""

from __future__ import annotations

from dataclasses import dataclass

from cyc.mir.callable_storage_abi import project_callable_storage_fields_for_abi
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.lower_contract import (
    ReturnCopyPayload,
    TupleReturnCallableMetadata,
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
    """拥有 tuple、variant 返回值及 return 路径 cleanup。"""

    host: LoweringHost

    def prepare_tuple_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 tuple 环境；借用值则复制全部可表示的成员 ABI metadata。"""

        return_type = required_mir_function_return_type(mir_function)
        return_storage_abi = value.callable_storage_abi or (
            mir_function_return_callable_storage_abi(mir_function)
        )
        return_metadata = project_callable_storage_fields_for_abi(return_storage_abi)
        tuple_metadata = TupleReturnCallableMetadata.from_sources(
            value.tuple_elem_callable_abis,
            mir_function.return_tuple_elem_callable_abis,
            return_metadata,
            value_list_elements=value.tuple_elem_list_elem_callable_abis,
            value_tuple_elements=value.tuple_elem_tuple_elem_callable_abis,
            value_dict_values=value.tuple_elem_dict_value_callable_abis,
        )
        if value.consume_tuple_environment_ownership():
            self.host._emit_dynamic_cleanup_deactivate_for_alloc(value)
            return value

        copied_value = mir_function.new_var("tuple_ret")
        copied_value.type = return_type
        self.host._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        copied_value.tuple_elem_callable_abis = tuple_metadata.direct_elements
        copied_value.tuple_elem_list_elem_callable_abis = tuple_metadata.list_elements
        copied_value.tuple_elem_tuple_elem_callable_abis = tuple_metadata.tuple_elements
        copied_value.tuple_elem_dict_value_callable_abis = tuple_metadata.dict_values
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
                        callable_metadata=tuple_metadata.as_metadata(),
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
        """移动自有 variant；借用值则复制 active member 与递归 ABI metadata。"""

        host = self.host
        if value.owns_cleanup_resource("variant"):
            value.mark_cleanup_ownership_moved("variant")
            host._emit_dynamic_cleanup_deactivate_for_alloc(value)
            return value

        return_type = required_mir_function_return_type(mir_function)
        return_storage_abi = value.callable_storage_abi or (
            mir_function_return_callable_storage_abi(mir_function)
        )
        return_metadata = project_callable_storage_fields_for_abi(return_storage_abi)
        copied_value = mir_function.new_var("variant_ret")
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
                opcode=Opcode.VARIANT_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value=VariantReturnCopyPayload(
                        variant_type=return_type,
                        callable_storage_abi=return_storage_abi,
                        callable_metadata=return_metadata,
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
        """按 ABI 顺序执行 return 前清理，并报告当前路径是否仍可发出 RET。"""

        host = self.host
        # 1. finally 可以用 return/raise 覆盖原 return；覆盖后不得继续当前路径。
        # 若返回值是直接构造的匿名 class 临时值，此时尚未标记 moved，finally 覆盖路径仍会释放它。
        host._emit_active_finally_bodies()
        if host._current_block.terminator is not None:
            return False

        # 2. 确认路径仍返回后，再转移直接返回临时 class 的所有权，并清理其余局部值。
        if moved_class_temp is not None:
            moved_class_temp.mark_cleanup_ownership_moved("class")
            host._emit_dynamic_cleanup_deactivate_for_alloc(moved_class_temp)
        host._emit_active_zero_cost_end_catch()
        host._emit_active_caught_exception_payload_cleanup()
        host._emit_function_exit_cleanups()
        return True


class AggregateReturnLoweringMixin:
    """兼容 façade，委托 aggregate return ownership 协作者。"""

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
