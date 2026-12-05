"""return 语句分派与返回类型所有权选择。"""

from __future__ import annotations

from dataclasses import dataclass

from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirListType,
    HirRefType,
    HirReturn,
    HirSetType,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirVrefType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import project_callable_storage_fields_for_abi
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.lower_contract import (
    ReturnCopyPayload,
    mir_function_return_callable_storage_abi,
    mir_function_return_type,
    required_mir_function_return_type,
)
from cyc.mir.lower_host import LoweringHost

__all__: list[str] = [
    "ReturnDispatchLoweringMixin",
    "ReturnDispatchLoweringOrchestrator",
]


@dataclass(slots=True)
class ReturnDispatchLoweringOrchestrator:
    """拥有 return 分派与返回值所有权选择。"""

    host: LoweringHost

    def lower(self, stmt: HirReturn) -> None:
        """降低 return 并按函数 ABI 发射退出清理。"""

        host = self.host
        host._emit_finally_override_exception_cleanup()
        host._emit_zero_cost_finally_override_exception_cleanup()
        if host._current_block.terminator is not None:
            return

        mir_function = host._current_func
        assert mir_function is not None, (
            "return lowering requires an active MIR function"
        )
        return_type = mir_function_return_type(mir_function)
        if stmt.value and host._is_none_type(return_type):
            _ = host._lower_expr(stmt.value)
            if not host._emit_return_exit_cleanups():
                return
            host._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
        elif stmt.value:
            value, value_type = host._lower_expr(stmt.value)
            value = self.prepare_value(
                source_expr=stmt.value,
                value=value,
                value_type=value_type,
                mir_function=mir_function,
            )
            if not host._emit_return_exit_cleanups():
                return
            host._current_block.terminator = MirInstr(
                opcode=Opcode.RET,
                lhs=MirOperand(kind="var", value=value),
            )
        else:
            if not host._emit_return_exit_cleanups():
                return
            host._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)

    def prepare_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar:
        """将表达式结果转换为符合函数返回所有权约定的 MIR 值。"""

        # 第一步：class/tuple 地址临时值只需物化；它们已有独立返回所有权。
        materialized = self.materialize_direct_value(
            source_expr=source_expr,
            value=value,
            value_type=value_type,
            mir_function=mir_function,
        )
        if materialized is not None:
            return materialized

        # 第二步：按返回类型选择 copy/move 规则，并同步递归 callable ABI metadata。
        host = self.host
        return_type = host._canonical_type(mir_function_return_type(mir_function))
        if isinstance(return_type, HirArrayType):
            return self.prepare_array_value(value, mir_function)
        if isinstance(return_type, HirFuncType):
            return host._prepare_callable_return_value(value, mir_function)
        if isinstance(return_type, HirListType):
            return host._prepare_list_return_value(value, mir_function)
        if isinstance(return_type, HirDictType):
            return host._prepare_dict_return_value(value, mir_function)
        if isinstance(return_type, HirSetType):
            return host._prepare_set_return_value(value, mir_function)
        if isinstance(return_type, HirTupleType):
            return host._prepare_tuple_return_value(value, mir_function)
        if is_variant_family_type(return_type):
            return host._prepare_variant_return_value(value, mir_function)
        return value

    def materialize_direct_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar | None:
        """物化已有独立所有权的地址值；其他值交给类型专属路径。"""

        is_reference_return = isinstance(
            mir_function_return_type(mir_function),
            (HirRefType, HirCrefType, HirVrefType),
        )
        if value.type_hint and not is_reference_return:
            loaded_value = mir_function.new_var("retval")
            loaded_value.type = mir_function_return_type(mir_function)
            self.host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=loaded_value,
                    lhs=MirOperand(kind="var", value=value),
                )
            )
            return loaded_value

        if not isinstance(source_expr, HirTupleLiteral):
            return None

        loaded_value = mir_function.new_var("retval")
        loaded_value.type = value_type
        self.host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded_value,
                lhs=MirOperand(kind="var", value=value),
            )
        )
        return loaded_value

    def prepare_array_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """复制 array 返回值，并保留元素的递归 callable ABI metadata。"""

        loaded_value = mir_function.new_var("retval")
        return_type = required_mir_function_return_type(mir_function)
        loaded_value.type = return_type
        host = self.host
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded_value,
                lhs=MirOperand(kind="var", value=value),
            )
        )
        host._copy_callable_storage_abi_preserving_existing(loaded_value, value)
        return_storage_abi = (
            loaded_value.callable_storage_abi
            or value.callable_storage_abi
            or mir_function_return_callable_storage_abi(mir_function)
        )
        copied_value = mir_function.new_var("array_ret")
        copied_value.type = return_type
        host._copy_callable_storage_abi_preserving_existing(copied_value, loaded_value)
        copied_value.callable_storage_abi = return_storage_abi
        return_metadata = project_callable_storage_fields_for_abi(return_storage_abi)
        host._apply_projected_callable_storage_metadata(
            copied_value,
            return_type,
            return_metadata,
        )
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ARRAY_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=loaded_value),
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


class ReturnDispatchLoweringMixin:
    """兼容 façade，委托 return lowering 协作者。"""

    def _lower_return(self: LoweringHost, stmt: HirReturn) -> None:
        ReturnDispatchLoweringOrchestrator(self).lower(stmt)

    def _prepare_return_value(
        self: LoweringHost,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar:
        return ReturnDispatchLoweringOrchestrator(self).prepare_value(
            source_expr=source_expr,
            value=value,
            value_type=value_type,
            mir_function=mir_function,
        )

    def _materialize_direct_return_value(
        self: LoweringHost,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar | None:
        return ReturnDispatchLoweringOrchestrator(self).materialize_direct_value(
            source_expr=source_expr,
            value=value,
            value_type=value_type,
            mir_function=mir_function,
        )

    def _prepare_array_return_value(
        self: LoweringHost,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        return ReturnDispatchLoweringOrchestrator(self).prepare_array_value(
            value,
            mir_function,
        )
