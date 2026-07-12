"""MirLowerer 的 return_dispatch 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.lower import (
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
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    is_variant_family_type,
    project_callable_storage_fields_for_abi,
)


class _MirLowererReturnDispatch:
    """封装 MIR lowering 的 return_dispatch 阶段。"""

    def _lower_return(self, stmt: HirReturn) -> None:
        self._emit_finally_override_exception_cleanup()
        self._emit_zero_cost_finally_override_exception_cleanup()
        if self._current_block.terminator is not None:
            return

        mir_function = self._current_func
        assert mir_function is not None, "return lowering requires an active MIR function"
        if stmt.value and self._is_none_type(mir_function.return_type):
            self._lower_expr(stmt.value)
            if not self._emit_return_exit_cleanups():
                return
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
        elif stmt.value:
            value, value_type = self._lower_expr(stmt.value)
            value = self._prepare_return_value(
                source_expr=stmt.value,
                value=value,
                value_type=value_type,
                mir_function=mir_function,
            )
            if not self._emit_return_exit_cleanups():
                return
            self._current_block.terminator = MirInstr(
                opcode=Opcode.RET,
                lhs=MirOperand(kind="var", value=value),
            )
        else:
            if not self._emit_return_exit_cleanups():
                return
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)

    def _prepare_return_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar:
        """将表达式结果转换为符合函数返回所有权约定的 MIR 值。"""

        # 第一步：class/tuple 地址临时值只需物化；它们已有独立返回所有权。
        materialized = self._materialize_direct_return_value(
            source_expr=source_expr,
            value=value,
            value_type=value_type,
            mir_function=mir_function,
        )
        if materialized is not None:
            return materialized

        # 第二步：按返回类型选择 copy/move 规则，并同步递归 callable ABI metadata。
        return_type = self._canonical_type(mir_function.return_type)
        if isinstance(return_type, HirArrayType):
            return self._prepare_array_return_value(value, mir_function)
        if isinstance(return_type, HirFuncType):
            return self._prepare_callable_return_value(value, mir_function)
        if isinstance(return_type, HirListType):
            return self._prepare_list_return_value(value, mir_function)
        if isinstance(return_type, HirDictType):
            return self._prepare_dict_return_value(value, mir_function)
        if isinstance(return_type, HirSetType):
            return self._prepare_set_return_value(value, mir_function)
        if isinstance(return_type, HirTupleType):
            return self._prepare_tuple_return_value(value, mir_function)
        if is_variant_family_type(return_type):
            return self._prepare_variant_return_value(value, mir_function)
        return value

    def _materialize_direct_return_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar | None:
        """物化已有独立所有权的地址值；其他值交给类型专属路径。"""

        is_reference_return = isinstance(
            mir_function.return_type,
            (HirRefType, HirCrefType, HirVrefType),
        )
        if value.type_hint and not is_reference_return:
            loaded_value = mir_function.new_var("retval")
            self._current_block.instructions.append(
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
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded_value,
                lhs=MirOperand(kind="var", value=value),
            )
        )
        return loaded_value

    def _prepare_array_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """复制 array 返回值，并保留元素的递归 callable ABI metadata。"""

        loaded_value = mir_function.new_var("retval")
        loaded_value.type = mir_function.return_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded_value,
                lhs=MirOperand(kind="var", value=value),
            )
        )
        self._copy_callable_storage_abi_preserving_existing(loaded_value, value)
        return_storage_abi = (
            loaded_value.callable_storage_abi
            or value.callable_storage_abi
            or mir_function.return_callable_storage_abi
        )
        copied_value = mir_function.new_var("array_ret")
        copied_value.type = mir_function.return_type
        self._copy_callable_storage_abi_preserving_existing(copied_value, loaded_value)
        copied_value.callable_storage_abi = return_storage_abi
        return_metadata = project_callable_storage_fields_for_abi(return_storage_abi)
        self._apply_projected_callable_storage_metadata(
            copied_value,
            mir_function.return_type,
            return_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ARRAY_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=loaded_value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "type": mir_function.return_type,
                        "callable_storage_abi": return_storage_abi,
                        **return_metadata,
                    },
                ),
            )
        )
        return copied_value
