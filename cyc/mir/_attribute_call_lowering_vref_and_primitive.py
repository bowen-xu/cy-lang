"""Attribute call lowering 的 vref_and_primitive 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.call_attr import (
    HirCall,
    HirDictType,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirSetType,
    HirTupleType,
    HirUrefType,
    MirInstr,
    MirOperand,
    Opcode,
    PrimitiveKind,
)


class _AttributeCallLoweringVrefAndPrimitive:
    """封装属性调用的 vref_and_primitive 阶段。"""

    def _lower_vref_method_call(self, expr: HirCall, obj, method_name: str):
        obj_var, _ = self._lower_expr(obj)
        resolved_method = getattr(expr, 'resolved_func', None)
        if resolved_method is None:
            raise NotImplementedError(f"unresolved vref method call: {method_name}")
        vref_call_can_use_clean_abi = self._vref_dynamic_call_can_use_clean_abi(expr)
        clean_vref_call = (
            vref_call_can_use_clean_abi
            and self._current_function_can_use_clean_dynamic_dispatch()
        )
        use_clean_vref_slot = clean_vref_call
        if use_clean_vref_slot:
            obj_var.vref_abi = "clean"
        method_args = self._complete_call_args(resolved_method, list(expr.args), expr.kwargs, skip_self=True)
        lowered_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            resolved_method,
            param_offset=1,
            allow_clean_callable_arg=False,
            clean_callable_param_indices=(
                getattr(resolved_method, "_vref_clean_callable_param_indices", set())
                if use_clean_vref_slot
                else set()
            ),
            load_class_value_args=True,
        )
        if not use_clean_vref_slot:
            name = getattr(resolved_method, "source_name", None) or getattr(resolved_method, "name", None) or method_name
            raise TypeError(
                f"{name}: unsupported legacy vref dynamic call; use clean vref ABI"
            )
        if use_clean_vref_slot:
            lowered_args = self._materialize_owned_attr_call_args(
                lowered_args,
                method_args,
                resolved_method,
                param_offset=1,
                clean_callable_param_indices=getattr(resolved_method, "_vref_clean_callable_param_indices", set()),
            )
        meta = {
            "method": resolved_method,
            "args": lowered_args,
            "target_type": obj.resolved_type.inner,
        }
        if use_clean_vref_slot:
            meta["vref_abi"] = "clean"
        v = self._current_func.new_var("vcall")
        v.type = expr.resolved_type
        result_type = self._canonical_type(expr.resolved_type)
        if clean_vref_call:
            self._mark_callable_result_storage_abi(
                v,
                result_type,
                returns_clean_callable=isinstance(result_type, HirFuncType),
                returns_clean_list=isinstance(result_type, HirListType),
                returns_clean_dict=isinstance(result_type, HirDictType),
                returns_clean_set=isinstance(result_type, HirSetType),
                returns_clean_tuple=isinstance(result_type, HirTupleType),
            )
            self._mark_ref_inner_clean_callable_storage_abi(v, result_type)
        else:
            self._mark_callable_result_storage_abi_from_function(
                v,
                result_type,
                resolved_method,
            )
        active_unwind_label = self._active_zero_cost_call_unwind_label() if clean_vref_call else None
        cleanup_unwind_label = None
        if active_unwind_label is None and self._clean_vref_call_may_unwind_for_function_cleanup(clean_vref_call):
            cleanup_unwind_label = self._zero_cost_function_cleanup_unwind_label(force=True)
        clean_invoke_unwind_label = active_unwind_label or cleanup_unwind_label
        if clean_invoke_unwind_label is not None:
            raw_obj = self._current_func.new_var("vref_obj")
            raw_obj.type = HirUrefType()
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=raw_obj,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={"extract_raw_object": True}),
            ))
            fn_var = self._current_func.new_var("vref_fn")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=fn_var,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={
                    "extract_method_ptr": True,
                    "method": resolved_method,
                    "target_type": obj.resolved_type.inner,
                    "vref_abi": "clean",
                }),
            ))
            self._emit_zero_cost_invoke_call(
                callee=MirOperand(kind='var', value=fn_var),
                args=[raw_obj, *lowered_args],
                dest=v,
                return_type=expr.resolved_type,
                unwind_label=clean_invoke_unwind_label,
            )
            return v, expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VREF_CALL,
            dest=v,
            lhs=MirOperand(kind='var', value=obj_var),
            rhs=MirOperand(kind='const', value=meta),
        ))
        return v, expr.resolved_type

    def _clean_vref_call_may_unwind_for_function_cleanup(self, clean_vref_call: bool) -> bool:
        if not clean_vref_call:
            return False
        if self._active_zero_cost_unwind_label() is not None:
            return False
        if getattr(self, "_active_zero_cost_catch_cleanup_label", lambda: None)() is not None:
            return False
        return self._zero_cost_function_needs_cleanup()

    def _lower_primitive_method_call(self, expr: HirCall, obj, method_name: str):
        primitive_target = self._primitive_method_target(obj.resolved_type, method_name)
        if primitive_target is False:
            return None
        obj_var, _ = self._lower_expr(obj)
        if isinstance(self._canonical_type(obj.resolved_type), HirPrimitiveType) and self._canonical_type(obj.resolved_type).kind == PrimitiveKind.STR:
            if method_name == "byte_at":
                idx_var, _ = self._lower_expr(expr.args[0])
                v = self._current_func.new_var("str_byte")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STR_BYTE_AT,
                    dest=v,
                    lhs=MirOperand(kind='var', value=obj_var),
                    rhs=MirOperand(kind='var', value=idx_var),
                ))
                return v, expr.resolved_type
            if method_name == "byte_slice":
                start_var, _ = self._lower_expr(expr.args[0])
                stop_var, _ = self._lower_expr(expr.args[1])
                v = self._current_func.new_var("str_slice")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STR_BYTE_SLICE,
                    dest=v,
                    lhs=MirOperand(kind='var', value=obj_var),
                    rhs=MirOperand(kind='const', value={
                        "start": start_var,
                        "stop": stop_var,
                    }),
                ))
                return v, expr.resolved_type
            if method_name == "codepoint_at":
                idx_var, _ = self._lower_expr(expr.args[0])
                v = self._current_func.new_var("str_codepoint")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STR_CODEPOINT_AT,
                    dest=v,
                    lhs=MirOperand(kind='var', value=obj_var),
                    rhs=MirOperand(kind='var', value=idx_var),
                ))
                return v, expr.resolved_type
            if method_name == "codepoint_len":
                v = self._current_func.new_var("str_codepoints")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STR_CODEPOINT_LEN,
                    dest=v,
                    lhs=MirOperand(kind='var', value=obj_var),
                ))
                return v, expr.resolved_type
            if method_name == "grapheme_len":
                v = self._current_func.new_var("str_graphemes")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STR_GRAPHEME_LEN,
                    dest=v,
                    lhs=MirOperand(kind='var', value=obj_var),
                ))
                return v, expr.resolved_type
        if primitive_target is None:
            return obj_var, expr.resolved_type
        v = self._current_func.new_var("method")
        v.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL,
            dest=v,
            lhs=MirOperand(kind='const', value=primitive_target),
            rhs=MirOperand(kind='const', value=[obj_var]),
        ))
        return v, expr.resolved_type
