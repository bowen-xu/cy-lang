"""Expression lowering 的 binary_and_operator_calls 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.expressions import (
    Any,
    HirBinOp,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirTypeExpr,
    HirTypeObjectType,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    project_callable_storage_fields_for_abi,
)


class _ExpressionLoweringBinaryAndOperatorCalls:
    """封装 MIR expression 的 binary_and_operator_calls 阶段。"""

    def _lower_binop_expr(self, expr: HirBinOp) -> tuple[MirVar, Any]:
        if expr.op in ("in", "notin", "not in"):
            return self._lower_membership_expr(expr)
        if self._is_tuple_comparison_expr(expr):
            return self._lower_tuple_comparison_expr(expr)
        if getattr(expr, "resolved_func", None) is not None:
            return self._lower_operator_call_expr(expr)

        mf = self._current_func
        lv, _ = self._lower_expr(expr.left)
        rv, _ = self._lower_expr(expr.right)

        if self._is_type_object_equality_expr(expr):
            v = mf.new_var("type_object_cmp")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=self._map_binop(expr.op),
                dest=v,
                lhs=MirOperand(kind="var", value=lv),
                rhs=MirOperand(kind="var", value=rv),
            ))
            return v, expr.resolved_type

        if (
            isinstance(getattr(expr.left, "resolved_type", None), HirRefType)
            and isinstance(getattr(expr.right, "resolved_type", None), HirPrimitiveType)
            and expr.op in ("+", "-")
        ):
            offset = rv
            if expr.op == "-":
                zero = self._make_const_0(mf)
                neg_offset = mf.new_var("ptr_neg")
                neg_offset.type = expr.right.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.SUB,
                    dest=neg_offset,
                    lhs=MirOperand(kind="var", value=zero),
                    rhs=MirOperand(kind="var", value=rv),
                ))
                offset = neg_offset
            v = mf.new_var("ptradd")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.PTR_ADD,
                dest=v,
                lhs=MirOperand(kind="var", value=lv),
                rhs=MirOperand(kind="var", value=offset),
            ))
            return v, expr.resolved_type

        if (
            isinstance(getattr(expr.left, "resolved_type", None), HirRefType)
            and isinstance(getattr(expr.right, "resolved_type", None), HirRefType)
            and expr.op == "-"
        ):
            v = mf.new_var("ptrdiff")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.PTR_DIFF,
                dest=v,
                lhs=MirOperand(kind="var", value=lv),
                rhs=MirOperand(kind="var", value=rv),
            ))
            return v, expr.resolved_type

        primitive_target = self._primitive_binop_target(expr, lv, rv)
        if primitive_target:
            v = self._current_func.new_var("popcall")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL,
                dest=v,
                lhs=MirOperand(kind="const", value=primitive_target.c_symbol or primitive_target.name),
                rhs=MirOperand(kind="const", value=[lv, rv]),
            ))
            return v, expr.resolved_type

        list_type = self._canonical_type(expr.resolved_type)
        if expr.op == "+" and isinstance(list_type, HirListType):
            callable_storage_abi = self._list_concat_callable_storage_abi(lv, rv)
            metadata = self._list_concat_callable_storage_metadata(lv, rv, callable_storage_abi)
            v = mf.new_var("list_concat")
            v.type = expr.resolved_type
            v.callable_storage_abi = callable_storage_abi
            self._apply_projected_callable_storage_metadata(v, list_type, metadata)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LIST_CONCAT,
                dest=v,
                lhs=MirOperand(kind="var", value=lv),
                rhs=MirOperand(kind="const", value={
                    "right": rv,
                    "elem_type": list_type.inner,
                    **metadata,
                    "callable_storage_abi": callable_storage_abi,
                }),
            ))
            v._list_owned = True
            return v, expr.resolved_type

        if self._requires_inline_primitive_binop(expr):
            raise TypeError(
                f"operator {expr.op!r} did not resolve to an overload or inline primitive builtin; "
                "direct numeric MIR opcode fallback is reserved for compiler-internal lowering"
            )

        v = mf.new_var("binop")
        v.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=self._map_binop(expr.op),
            dest=v,
            lhs=MirOperand(kind="var", value=lv),
            rhs=MirOperand(kind="var", value=rv),
        ))
        return v, expr.resolved_type

    def _is_type_object_equality_expr(self, expr: HirBinOp) -> bool:
        if expr.op not in {"==", "!="}:
            return False
        left_type = self._canonical_type(getattr(expr.left, "resolved_type", None))
        right_type = self._canonical_type(getattr(expr.right, "resolved_type", None))
        left_is_type_object = isinstance(left_type, HirTypeObjectType)
        right_is_type_object = isinstance(right_type, HirTypeObjectType)
        left_is_type_id_expr = isinstance(expr.left, HirTypeExpr)
        right_is_type_id_expr = isinstance(expr.right, HirTypeExpr)
        return (
            left_is_type_object
            and (right_is_type_object or right_is_type_id_expr)
        ) or (
            right_is_type_object
            and (left_is_type_object or left_is_type_id_expr)
        )

    def _requires_inline_primitive_binop(self, expr: HirBinOp) -> bool:
        comparison_ops = {"==", "!=", "<", "<=", ">", ">="}
        if expr.op not in {"+", "-", "*", "/", "//", "%", "&", "|", "^", "<<", ">>"} | comparison_ops:
            return False
        operand_types = (getattr(expr.left, "resolved_type", None), getattr(expr.right, "resolved_type", None))
        types = operand_types if expr.op in comparison_ops else (*operand_types, expr.resolved_type)
        return any(self._type_requires_inline_primitive_operator(typ) for typ in types)

    def _list_concat_callable_storage_abi(self, left: MirVar, right: MirVar):
        left_abi = getattr(left, "callable_storage_abi", None)
        right_abi = getattr(right, "callable_storage_abi", None)
        if left_abi is not None and left_abi == right_abi and getattr(left_abi, "kind", None) == "list":
            return left_abi
        return None

    def _list_concat_callable_storage_metadata(self, left: MirVar, right: MirVar, callable_storage_abi) -> dict[str, object]:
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

    def _lower_operator_call_expr(self, expr: HirBinOp) -> tuple[MirVar, Any]:
        receiver = self._lower_lvalue_addr(expr.left) if self._is_lowerable_lvalue_expr(expr.left) else self._lower_expr(expr.left)[0]
        resolved_func = expr.resolved_func
        completed_args = [receiver] + list(getattr(expr, "_operator_args", [expr.right]))
        params = list(getattr(resolved_func, "params", [])) if resolved_func is not None else []
        allow_clean_callable_arg = self._call_site_uses_clean_value_param_abi(resolved_func)

        lowered_args = []
        for index, arg in enumerate(completed_args):
            if isinstance(arg, MirVar):
                lowered_args.append(arg)
            else:
                expected_type = (
                    params[index].type_annotation or getattr(params[index], "resolved_type", None)
                    if index < len(params)
                    else getattr(arg, "resolved_type", None)
                )
                lowered_args.append(
                    self._lower_expr_with_callable_abi_context(
                        arg,
                        expected_type=expected_type,
                        allow_clean_callable=allow_clean_callable_arg,
                    )[0]
        )
        operator_args_need_cleanup = False
        if self._current_function_uses_zero_cost_call_cleanup():
            cleanup_vars = getattr(self, "_cleanup_vars", [])
            cleanup_count = len(cleanup_vars)
            materialized_args = [lowered_args[0]]
            if len(lowered_args) > 1:
                materialized_args.extend(
                    self._materialize_owned_call_args(
                        lowered_args[1:],
                        completed_args[1:],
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
        operator_may_unwind = self._operator_call_may_unwind_in_zero_cost_context(resolved_func)
        if not operator_args_need_cleanup and not operator_may_unwind:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL,
                dest=v,
                lhs=MirOperand(kind="const", value=callee_name),
                rhs=MirOperand(kind="const", value=lowered_args),
            ))
        else:
            self._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=callee_name),
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(resolved_func),
            )
        return v, expr.resolved_type

    def _operator_call_may_unwind_in_zero_cost_context(self, resolved_func) -> bool:
        if resolved_func is None:
            return True
        may_unwind = getattr(self, "_function_may_unwind_in_zero_cost_context", None)
        if may_unwind is None:
            return True
        return may_unwind(resolved_func, set())
