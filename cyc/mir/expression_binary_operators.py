"""MIR lowering for binary expressions and overloaded operator calls."""

from __future__ import annotations

from abc import ABC
from collections.abc import Callable
from typing import TYPE_CHECKING, cast, override

__all__: list[str] = ["ExpressionBinaryAndOperatorCallLoweringMixin"]

from cyc.hir.nodes import (
    HirBinOp,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirIsinstance,
    HirListType,
    HirLiteral,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirType,
    HirTypeExpr,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnresolvedType,
)
from cyc.mir.call_class_snapshots import (
    CallClassSnapshotHost,
    release_call_class_arg_snapshots,
    snapshot_by_value_class_arg,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.expression_contract import (
    ExpressionLoweringResult,
    ListConcatPayload,
    grounded_function_symbol,
    mir_callable_storage_abi,
)
from cyc.mir.ir import (
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)

if TYPE_CHECKING:
    from cyc.mir.expression_host import ExpressionLoweringContext

    _ExpressionBinaryAndOperatorCallHost = ExpressionLoweringContext
else:

    class _ExpressionBinaryAndOperatorCallHost:
        """Empty runtime base class; replaced by the full host contract during static checking."""


def _static_short_circuit_value(
    expression: HirExpression,
    *,
    resolved_isinstance_value: Callable[[HirExpression], bool | None],
) -> bool | None:
    """Prove only boolean conditions independent of runtime numeric precision."""
    if isinstance(expression, HirLiteral) and isinstance(expression.value, bool):
        return expression.value
    if isinstance(expression, HirIsinstance):
        if expression.exception_reflection_kind is not None:
            return None
        return resolved_isinstance_value(expression)
    if isinstance(expression, HirUnaryOp) and expression.op == "not":
        value = _static_short_circuit_value(
            expression.operand, resolved_isinstance_value=resolved_isinstance_value
        )
        return None if value is None else not value
    if (
        isinstance(expression, HirBinOp)
        and expression.resolved_operator_function is None
        and expression.op in ("and", "or")
    ):
        left = _static_short_circuit_value(
            expression.left, resolved_isinstance_value=resolved_isinstance_value
        )
        if expression.op == "and" and left is False:
            return False
        if expression.op == "or" and left is True:
            return True
        if left is not None:
            return _static_short_circuit_value(
                expression.right, resolved_isinstance_value=resolved_isinstance_value
            )
    return None


class ExpressionBinaryAndOperatorCallLoweringMixin(
    _ExpressionBinaryAndOperatorCallHost,
    ABC,
):
    """Lower binary expressions, inline operations, and resolved operator calls."""

    @override
    def _lower_binop_expr(self, expr: HirBinOp) -> ExpressionLoweringResult:
        if expr.op in ("in", "notin", "not in"):
            return self._lower_membership_expr(expr)
        if self._is_tuple_comparison_expr(expr):
            return self._lower_tuple_comparison_expr(expr)
        if expr.resolved_operator_function is not None:
            return self._lower_operator_call_expr(expr)

        if expr.op in ("and", "or"):
            return self._lower_short_circuit_expr(expr)

        mf = self._current_func
        lv, _ = self._lower_expr(expr.left)
        rv, _ = self._lower_expr(expr.right)

        if self._is_type_object_equality_expr(expr):
            v = mf.new_var("type_object_cmp")
            v.type = expr.resolved_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=self._map_binop(expr.op),
                    dest=v,
                    lhs=MirOperand(kind="var", value=lv),
                    rhs=MirOperand(kind="var", value=rv),
                )
            )
            return v, expr.resolved_type

        if (
            isinstance(expr.left.resolved_type, HirPrimitiveType)
            and isinstance(expr.right.resolved_type, HirPtrType)
            and expr.op == "+"
        ):
            v = mf.new_var("ptradd")
            v.type = expr.resolved_type
            self._mark_ref_inner_clean_callable_storage_abi(v, expr.resolved_type)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.PTR_ADD,
                    dest=v,
                    lhs=MirOperand(kind="var", value=rv),
                    rhs=MirOperand(kind="var", value=lv),
                )
            )
            return v, expr.resolved_type

        if (
            isinstance(expr.left.resolved_type, HirRefType)
            and isinstance(expr.right.resolved_type, HirPrimitiveType)
            and expr.op in ("+", "-")
        ):
            offset = rv
            if expr.op == "-":
                zero = self._make_const_0(mf)
                neg_offset = mf.new_var("ptr_neg")
                neg_offset.type = expr.right.resolved_type
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.SUB,
                        dest=neg_offset,
                        lhs=MirOperand(kind="var", value=zero),
                        rhs=MirOperand(kind="var", value=rv),
                    )
                )
                offset = neg_offset
            v = mf.new_var("ptradd")
            v.type = expr.resolved_type
            if isinstance(self._canonical_type(expr.resolved_type), HirPtrType):
                self._mark_ref_inner_clean_callable_storage_abi(v, expr.resolved_type)
            else:
                self._copy_callable_storage_abi(v, lv)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.PTR_ADD,
                    dest=v,
                    lhs=MirOperand(kind="var", value=lv),
                    rhs=MirOperand(kind="var", value=offset),
                )
            )
            return v, expr.resolved_type

        if (
            isinstance(expr.left.resolved_type, HirRefType)
            and isinstance(expr.right.resolved_type, HirRefType)
            and expr.op == "-"
        ):
            v = mf.new_var("ptrdiff")
            v.type = expr.resolved_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.PTR_DIFF,
                    dest=v,
                    lhs=MirOperand(kind="var", value=lv),
                    rhs=MirOperand(kind="var", value=rv),
                )
            )
            return v, expr.resolved_type

        primitive_target = self._primitive_binop_target(expr, lv, rv)
        if primitive_target:
            v = self._current_func.new_var("popcall")
            v.type = expr.resolved_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CALL,
                    dest=v,
                    lhs=MirOperand(
                        kind="const", value=grounded_function_symbol(primitive_target)
                    ),
                    rhs=MirOperand(kind="const", value=[lv, rv]),
                )
            )
            return v, expr.resolved_type

        list_type = self._canonical_type(expr.resolved_type)
        if expr.op == "+" and isinstance(list_type, HirListType):
            callable_storage_abi = self._list_concat_callable_storage_abi(lv, rv)
            metadata = self._list_concat_callable_storage_metadata(
                lv,
                rv,
                callable_storage_abi,
            )
            v = mf.new_var("list_concat")
            v.type = expr.resolved_type
            v.callable_storage_abi = callable_storage_abi
            self._apply_projected_callable_storage_metadata(v, list_type, metadata)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LIST_CONCAT,
                    dest=v,
                    lhs=MirOperand(kind="var", value=lv),
                    rhs=MirOperand(
                        kind="const",
                        value=ListConcatPayload(
                            right=rv,
                            element_type=list_type.inner,
                            callable_storage_abi=callable_storage_abi,
                            callable_metadata=metadata,
                        ).as_metadata(),
                    ),
                )
            )
            self._mark_callable_result_storage_abi(v, expr.resolved_type)
            return v, expr.resolved_type

        if self._requires_inline_primitive_binop(expr):
            message = (
                f"operator {expr.op!r} did not resolve to an overload or inline primitive "
                "builtin; direct numeric MIR opcode fallback is reserved for "
                "compiler-internal lowering"
            )
            raise TypeError(message)

        v = mf.new_var("binop")
        v.type = expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=self._map_binop(expr.op),
                dest=v,
                lhs=MirOperand(kind="var", value=lv),
                rhs=MirOperand(kind="var", value=rv),
            )
        )
        return v, expr.resolved_type

    @override
    def _lower_short_circuit_expr(self, expr: HirBinOp) -> ExpressionLoweringResult:
        """Determine whether the right operand is evaluated based on the left operand."""

        function = self._current_func
        static_left = _static_short_circuit_value(
            expr.left, resolved_isinstance_value=self._static_condition_bool
        )
        left, _ = self._lower_expr(expr.left)
        condition = self._ensure_i1(left)
        if (expr.op == "and" and static_left is False) or (
            expr.op == "or" and static_left is True
        ):
            # LHS already evaluated; static short-circuit path does not construct or clean up RHS.
            condition.type = expr.resolved_type
            return condition, expr.resolved_type
        result_slot = function.new_var("logical_result_slot")
        result_slot.type = expr.resolved_type
        entry = function.entry_block or self._current_block
        allocation_index = 0
        while allocation_index < len(entry.instructions):
            instruction = entry.instructions[allocation_index]
            if not isinstance(instruction, MirInstr) or instruction.opcode != Opcode.ALLOCA:
                break
            allocation_index += 1
        entry.instructions.insert(
            allocation_index, MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=condition),
                rhs=MirOperand(kind="var", value=result_slot),
            )
        )
        right_block = function.new_block("logical_rhs")
        merge_block = function.new_block("logical_merge")
        targets = (
            (right_block.label, merge_block.label)
            if expr.op == "and"
            else (merge_block.label, right_block.label)
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=condition),
            rhs=MirOperand(kind="const", value=targets),
        )
        self._set_current_block(right_block)
        cleanup_count = len(self._cleanup_vars)
        if self._dynamic_cleanup_stack is not None:
            with self._dynamic_temp_allocation_region():
                right, _ = self._lower_expr(expr.right)
        else:
            right, _ = self._lower_expr(expr.right)
            if self._cleanup_range_has_effect(cleanup_count, len(self._cleanup_vars)):
                raise NotImplementedError(
                    "short-circuit operand with scope-owned temporaries requires "
                    + "conditional lifetime tracking"
                )
        right_condition = self._ensure_i1(right)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=right_condition),
                rhs=MirOperand(kind="var", value=result_slot),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=merge_block.label),
        )
        self._set_current_block(merge_block)
        result = function.new_var("logical_result")
        result.type = expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result,
                lhs=MirOperand(kind="var", value=result_slot),
            )
        )
        return result, expr.resolved_type

    def _is_type_object_equality_expr(self, expr: HirBinOp) -> bool:
        if expr.op not in {"==", "!="}:
            return False
        left_type = self._canonical_type(expr.left.resolved_type)
        right_type = self._canonical_type(expr.right.resolved_type)
        left_is_type_object = isinstance(left_type, HirTypeObjectType)
        right_is_type_object = isinstance(right_type, HirTypeObjectType)
        left_is_type_id_expr = isinstance(expr.left, HirTypeExpr)
        right_is_type_id_expr = isinstance(expr.right, HirTypeExpr)
        return (
            left_is_type_object and (right_is_type_object or right_is_type_id_expr)
        ) or (right_is_type_object and (left_is_type_object or left_is_type_id_expr))

    def _requires_inline_primitive_binop(self, expr: HirBinOp) -> bool:
        comparison_ops = {"==", "!=", "<", "<=", ">", ">="}
        arithmetic_ops = {"+", "-", "*", "/", "//", "%", "&", "|", "^", "<<", ">>"}
        if expr.op not in arithmetic_ops | comparison_ops:
            return False
        operand_types = (expr.left.resolved_type, expr.right.resolved_type)
        types = (
            operand_types
            if expr.op in comparison_ops
            else (*operand_types, expr.resolved_type)
        )
        return any(self._type_requires_inline_primitive_operator(typ) for typ in types)

    def _list_concat_callable_storage_abi(
        self,
        left: MirVar,
        right: MirVar,
    ) -> CallableStorageAbi | None:
        left_abi = mir_callable_storage_abi(left)
        right_abi = mir_callable_storage_abi(right)
        if left_abi is not None and left_abi == right_abi and left_abi.kind == "list":
            return left_abi
        return None

    def _list_concat_callable_storage_metadata(
        self,
        left: MirVar,
        right: MirVar,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> dict[str, object]:
        metadata = project_callable_storage_fields_for_abi(callable_storage_abi)
        left_metadata = self._project_list_element_callable_metadata(left)
        right_metadata = self._project_list_element_callable_metadata(right)
        for key, left_value in left_metadata.items():
            if metadata.get(key) is not None:
                continue
            right_value = right_metadata.get(key)
            if left_value is not None and left_value == right_value:
                metadata[key] = left_value
        return metadata

    def _lower_operator_call_expr(self, expr: HirBinOp) -> ExpressionLoweringResult:
        receiver_is_lvalue = self._is_lowerable_lvalue_expr(expr.left)
        receiver = (
            self._lower_lvalue_addr(expr.left)
            if receiver_is_lvalue
            else self._lower_expr(expr.left)[0]
        )
        if not receiver_is_lvalue:
            receiver = snapshot_by_value_class_arg(
                cast(CallClassSnapshotHost, cast(object, self)),
                receiver,
                expr.left.resolved_type,
                param=None,
                is_captured_param=False,
                is_lvalue_arg=False,
            )
        resolved_func = expr.resolved_operator_function
        if not isinstance(resolved_func, HirFunction):
            raise TypeError("resolved operator target must be a HirFunction")
        operator_arguments = expr.operator_arguments or [expr.right]
        completed_args: list[MirVar | HirExpression] = [receiver, *operator_arguments]
        params = resolved_func.params
        allow_clean_callable_arg = self._call_site_uses_clean_value_param_abi(
            resolved_func
        )

        lowered_args: list[MirVar] = []
        for index, arg in enumerate(completed_args):
            if isinstance(arg, MirVar):
                lowered_args.append(arg)
            else:
                param_node = params[index] if index < len(params) else None
                expected_type = (
                    params[index].type_annotation or params[index].resolved_type
                    if index < len(params)
                    else arg.resolved_type
                )
                lowered_arg = self._lower_expr_with_callable_abi_context(
                    arg,
                    expected_type=expected_type,
                    allow_clean_callable=allow_clean_callable_arg,
                )[0]
                canonical_expected = self._canonical_type(expected_type)
                canonical_actual = self._canonical_type(
                    cast("HirType | None", lowered_arg.type)
                )
                if (
                    isinstance(canonical_expected, HirCrefType)
                    and not isinstance(canonical_actual, (HirRefType, HirCrefType))
                    and not lowered_arg.type_hint
                ):
                    cref_slot = self._current_func.new_var("op_cref_arg")
                    cref_slot.type = canonical_expected.inner
                    inner_canonical = self._canonical_type(canonical_expected.inner)
                    if (
                        isinstance(inner_canonical, HirUnresolvedType)
                        and inner_canonical.name in self._class_fields
                    ):
                        cref_slot.type_hint = inner_canonical.name
                    entry = self._current_func.entry_block or self._current_block
                    insert_at = 0
                    while insert_at < len(entry.instructions):
                        inst = entry.instructions[insert_at]
                        if not isinstance(inst, MirInstr) or inst.opcode != Opcode.ALLOCA:
                            break
                        insert_at += 1
                    entry.instructions.insert(
                        insert_at, MirInstr(opcode=Opcode.ALLOCA, dest=cref_slot)
                    )
                    self._current_block.instructions.append(
                        MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind="var", value=lowered_arg),
                            rhs=MirOperand(kind="var", value=cref_slot),
                        )
                    )
                    if (
                        isinstance(inner_canonical, HirUnresolvedType)
                        and self._class_has_cleanup_effect(inner_canonical.name)
                    ):
                        self._register_initialized_class_cleanup(
                            cref_slot.name, inner_canonical.name
                        )
                    lowered_arg = cref_slot
                lowered_arg = snapshot_by_value_class_arg(
                    cast(CallClassSnapshotHost, cast(object, self)),
                    lowered_arg,
                    expected_type,
                    param=param_node,
                    is_captured_param=False,
                    is_lvalue_arg=False,
                )
                lowered_args.append(lowered_arg)
        operator_args_need_cleanup = False
        if self._current_function_uses_zero_cost_call_cleanup():
            cleanup_vars = self._cleanup_vars
            cleanup_count = len(cleanup_vars)
            materialized_args = [lowered_args[0]]
            if len(lowered_args) > 1:
                materialized_args.extend(
                    self._materialize_owned_call_args(
                        lowered_args[1:],
                        operator_arguments,
                        params,
                        param_offset=1,
                        clean_callable_params=allow_clean_callable_arg,
                    )
                )
            for _arg_var in materialized_args:
                if len(cleanup_vars) != cleanup_count:
                    operator_args_need_cleanup = True
                    cleanup_count = len(cleanup_vars)
            lowered_args = [
                *materialized_args,
            ]

        callee_name = self._lowered_function_name(resolved_func)

        v = self._current_func.new_var("opcall")
        v.type = expr.resolved_type
        operator_may_unwind = self._operator_call_may_unwind_in_zero_cost_context(
            resolved_func
        )
        if not operator_args_need_cleanup and not operator_may_unwind:
            release_call_class_arg_snapshots(
                cast(CallClassSnapshotHost, cast(object, self)),
                lowered_args,
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CALL,
                    dest=v,
                    lhs=MirOperand(kind="const", value=callee_name),
                    rhs=MirOperand(kind="const", value=lowered_args),
                )
            )
        else:
            _ = self._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=callee_name),
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(
                    resolved_func
                ),
            )
        return v, expr.resolved_type

    def _operator_call_may_unwind_in_zero_cost_context(
        self,
        resolved_func: HirFunction | None,
    ) -> bool:
        if resolved_func is None:
            return True
        return self._function_exception_effect_summary(
            resolved_func,
            set(),
        ).may_unwind
