"""MIR lowering for function and method call expressions."""

from __future__ import annotations

from cyc.hir.nodes import *
from cyc.mir.exception_abi import (
    ExceptionStateSlots,
    append_exception_state_args,
    exception_state_values,
    uses_explicit_exception_state_abi,
)
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirBeginCatchInstr,
    MirBuildStrValueInstr,
    MirCatchClause,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirEndCatchInstr,
    MirInvokeTerminator,
    MirLandingPad,
    MirThrowTerminator,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.call_attr import AttributeCallLoweringMixin
from cyc.mir.call_builtins import BuiltinCallLoweringMixin


class CallExpressionLoweringMixin(AttributeCallLoweringMixin, BuiltinCallLoweringMixin):
    """Lower direct calls, method calls, constructors, and call-like deref."""

    def _call_site_uses_clean_value_param_abi(self, func: HirFunction | None) -> bool:
        if func is None:
            return True
        if hasattr(self, "_call_site_should_use_explicit_exception_abi"):
            return not self._call_site_should_use_explicit_exception_abi(
                func,
                self._lowered_function_name(func),
            )
        return bool(getattr(self, "_function_supports_zero_cost_fast_path", lambda _func: False)(func))

    def _lower_call_expr(self, expr: HirCall):
        self._lower_call_unpack_temps(expr)

        deref_call = self._lower_explicit_deref_call(expr)
        if deref_call is not None:
            return deref_call

        attr_callable_value_call = (
            isinstance(expr.callee, HirAttr)
            and getattr(expr, "resolved_func", None) is None
            and isinstance(self._canonical_type(getattr(expr.callee, "resolved_type", None)), HirFuncType)
        )
        if isinstance(expr.callee, HirAttr) and not attr_callable_value_call:
            return self._lower_attr_call_expr(expr)

        interface_ctor = self._lower_interface_type_object_constructor_call(expr)
        if interface_ctor is not None:
            return interface_ctor

        variant_ctor = self._lower_variant_type_object_constructor_call(expr)
        if variant_ctor is not None:
            return variant_ctor

        # Constructor call through a statically-known type object: T(args).
        ctor_class = self._constructor_class_for_call(expr)
        if ctor_class is not None:
            class_name = ctor_class.name
            struct_var = self._current_func.new_var(f"{class_name}_ctor")
            struct_var.type = expr.resolved_type
            struct_var.type_hint = class_name
            self._cleanup_vars.append(("class", struct_var.name, class_name))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ALLOCA, dest=struct_var,
            ))
            ctor = self._resolved_constructor_for_call(expr)
            self._emit_constructor_call(
                class_name=class_name,
                self_var=struct_var,
                ctor=ctor,
                args=self._lower_constructor_arg_exprs(ctor, expr),
            )
            return struct_var, None

        if getattr(expr, "_type_object_zero_call", False):
            return self._zero_value(self._current_func, expr.resolved_type), expr.resolved_type
    
        callee_name = "unknown"
        resolved_func = None
        if isinstance(expr.callee, HirNameRef):
            callee_name = expr.callee.name
        
            # Grounded extern calls
            if self._grounding.is_function(callee_name):
                return self._emit_grounded_call(callee_name, expr.args), None

            builtin_call = self._lower_builtin_call_expr(expr, callee_name)
            if builtin_call is not None:
                return builtin_call

            if expr.callee.resolved_def and isinstance(expr.callee.resolved_def, HirVarDecl):
                var_decl = expr.callee.resolved_def
                if (
                    var_decl.initializer
                    and isinstance(var_decl.initializer, HirNameRef)
                    and not (
                        var_decl.type_annotation is not None
                        and isinstance(self._canonical_type(var_decl.type_annotation), HirFuncType)
                    )
                ):
                    callee_name = var_decl.initializer.name
                    if var_decl.initializer.resolved_def and isinstance(var_decl.initializer.resolved_def, HirFunction):
                        resolved_func = var_decl.initializer.resolved_def
            elif expr.callee.resolved_def and isinstance(expr.callee.resolved_def, HirFunction):
                resolved_func = expr.callee.resolved_def
        if getattr(expr, 'resolved_func', None) is not None:
            resolved_func = expr.resolved_func
            callee_name = self._lowered_function_name(resolved_func)

        callee_value = None
        callee_func_type = self._canonical_type(getattr(expr.callee, "resolved_type", None))
        if resolved_func is None and isinstance(callee_func_type, HirFuncType):
            callee_value, _ = self._lower_expr(expr.callee)
    
        # Build args with captured variables
        args = list(expr.args)
        if resolved_func and expr.kwargs:
            args = self._complete_call_args(resolved_func, args, expr.kwargs)
        if resolved_func and hasattr(resolved_func, 'captured_vars'):
            by_ref_ids = {id(captured) for captured in getattr(resolved_func, "captured_by_ref", [])}
            for captured in resolved_func.captured_vars:
                captured_expr = HirNameRef(name=captured.name, resolved_def=captured)
                if id(captured) in by_ref_ids:
                    captured_expr._pass_lvalue_addr = True
                args.append(captured_expr)
    
        if resolved_func and len(args) < len(resolved_func.params):
            args = self._complete_call_args(resolved_func, args, {})
    
        lowered_args = []
        callee_params = list(getattr(resolved_func, "params", [])) if resolved_func is not None else []
        allow_clean_callable_arg = self._call_site_uses_clean_value_param_abi(resolved_func)
        for index, arg in enumerate(args):
            if getattr(arg, "_pass_lvalue_addr", False):
                av = self._lower_lvalue_addr(arg)
            else:
                expected_type = (
                    callee_params[index].type_annotation
                    if index < len(callee_params)
                    else getattr(arg, "resolved_type", None)
                )
                av, _ = self._lower_expr_with_callable_abi_context(
                    arg,
                    expected_type=expected_type,
                    allow_clean_callable=allow_clean_callable_arg,
                )
            lowered_args.append(av)
        clean_callable_call = False
        legacy_direct_bridge_state: ExceptionStateSlots | None = None
        explicit_clean_bridge_state: ExceptionStateSlots | None = None
        if callee_value is not None:
            clean_callable_call = getattr(callee_value, "callable_abi", None) == "clean"
            uses_exception_abi = self._exc_state is not None and not clean_callable_call
            if clean_callable_call:
                lowered_args = self._materialize_owned_call_args(
                    lowered_args,
                    args,
                    callee_params,
                    clean_callable_params=True,
                )
                if (
                    self._exc_state is not None
                    and self._current_func is not None
                    and uses_explicit_exception_state_abi(self._current_func)
                ):
                    explicit_clean_bridge_state = self._exc_state
            elif self._uses_zero_cost_exceptions() and self._exc_state is None:
                legacy_direct_bridge_state = self._alloc_exception_state("legacy_callable_exc_state")
                append_exception_state_args(lowered_args, legacy_direct_bridge_state)
                uses_exception_abi = True
            if uses_exception_abi:
                append_exception_state_args(lowered_args, self._exc_state)
        else:
            direct_call_uses_clean_params = self._call_site_uses_clean_value_param_abi(resolved_func)
            if getattr(self, "_uses_zero_cost_exceptions", lambda: False)() and self._exc_state is None:
                lowered_args = self._materialize_owned_call_args(
                    lowered_args,
                    args,
                    callee_params,
                    clean_callable_params=direct_call_uses_clean_params,
                )
            legacy_direct_bridge_state = self._prepare_zero_cost_legacy_call_bridge(
                resolved_func,
                callee_name,
                lowered_args,
            )
            uses_exception_abi = legacy_direct_bridge_state is not None
            if legacy_direct_bridge_state is None:
                uses_exception_abi = self._append_exception_abi_args_for_call(
                    resolved_func,
                    callee_name,
                    lowered_args,
                )
            if not uses_exception_abi:
                explicit_clean_bridge_state = self._prepare_explicit_state_clean_call_bridge(resolved_func)
    
        v = self._current_func.new_var("call")
        v.type = expr.resolved_type
        result_targets = self._call_result_static_targets(expr, resolved_func)
        if isinstance(self._canonical_type(expr.resolved_type), HirFuncType):
            v._callable_env_owned = True
            if self._call_result_targets_all_return(
                result_targets,
                self._function_returns_clean_callable_value,
            ):
                v.callable_abi = "clean"
        elif isinstance(self._canonical_type(expr.resolved_type), HirListType):
            v._list_owned = True
            returns_clean_list = self._call_result_targets_all_return(
                result_targets,
                self._function_returns_clean_callable_list_value,
            )
            if returns_clean_list:
                if isinstance(self._canonical_type(expr.resolved_type.inner), HirFuncType):
                    v.list_elem_callable_abi = "clean"
                v.list_elem_list_elem_callable_abi = self._list_elem_list_elem_callable_abi_for_clean_signature(
                    expr.resolved_type
                )
                v.list_elem_tuple_elem_callable_abis = self._list_elem_tuple_callable_abis_for_clean_signature(
                    expr.resolved_type
                )
                if isinstance(self._canonical_type(expr.resolved_type.inner), HirDictType):
                    v.list_elem_dict_value_callable_abi = self._dict_value_callable_abi_for_clean_signature(
                        expr.resolved_type.inner
                    )
                v.list_elem_dict_value_list_elem_callable_abi = self._list_elem_dict_value_callable_abi_for_clean_signature(
                    expr.resolved_type
                )
                v.list_elem_dict_value_tuple_elem_callable_abis = self._list_elem_dict_tuple_callable_abis_for_clean_signature(
                    expr.resolved_type
                )
        elif isinstance(self._canonical_type(expr.resolved_type), HirDictType):
            v._dict_owned = True
            returns_clean_dict = self._call_result_targets_all_return(
                result_targets,
                self._function_returns_clean_callable_dict_value,
            )
            if returns_clean_dict:
                v.dict_value_callable_abi = self._dict_value_callable_abi_for_clean_signature(expr.resolved_type)
                v.dict_value_list_elem_callable_abi = self._dict_value_list_elem_callable_abi_for_clean_signature(
                    expr.resolved_type
                )
                v.dict_value_tuple_elem_callable_abis = self._dict_value_tuple_callable_abis_for_clean_signature(
                    expr.resolved_type
                )
        elif isinstance(self._canonical_type(expr.resolved_type), HirSetType):
            v._set_owned = True
            if self._call_result_targets_all_return(
                result_targets,
                self._function_returns_clean_callable_set_value,
            ):
                v.set_elem_callable_abi = "clean"
        elif isinstance(self._canonical_type(expr.resolved_type), HirTupleType):
            v.tuple_elem_callable_abis = (
                self._tuple_type_callable_abis_for_clean_signature(expr.resolved_type)
                if self._call_result_targets_all_return(
                    result_targets,
                    self._function_returns_clean_callable_tuple_value,
                )
                else None
            )
            if self._tuple_needs_cleanup(expr.resolved_type):
                v._tuple_env_owned = True
        elif self._tuple_needs_cleanup(expr.resolved_type):
            v._tuple_env_owned = True
        call_callee = (
            MirOperand(kind='var', value=callee_value, type=callee_func_type)
            if callee_value is not None
            else MirOperand(kind='const', value=callee_name)
        )
        if legacy_direct_bridge_state is not None:
            self._emit_call_with_zero_cost_legacy_bridge(
                callee=call_callee,
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                state=legacy_direct_bridge_state,
            )
            return v, expr.resolved_type
        if explicit_clean_bridge_state is not None:
            self._emit_call_with_explicit_state_clean_bridge(
                callee=call_callee,
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                state=explicit_clean_bridge_state,
            )
            return v, expr.resolved_type
        emitted_invoke = self._emit_call_or_invoke(
            callee=call_callee,
            args=lowered_args,
            dest=v,
            return_type=expr.resolved_type,
            may_unwind_for_cleanup=(
                self._call_may_unwind_for_function_cleanup(resolved_func, uses_exception_abi)
                or self._clean_callable_call_may_unwind_for_function_cleanup(clean_callable_call)
            ),
        )
        if uses_exception_abi and not emitted_invoke:
            self._emit_exception_check_after_call()
        return v, expr.resolved_type

    def _materialize_owned_call_args(
        self,
        lowered_args: list,
        arg_exprs: list,
        params: list,
        *,
        param_offset: int = 0,
        clean_callable_params: bool = True,
        clean_callable_param_indices: set[int] | None = None,
    ) -> list:
        materialized_args = []
        for index, (arg_var, arg_expr) in enumerate(zip(lowered_args, arg_exprs)):
            param_index = index + param_offset
            param_type = self._call_param_type_at(params, param_index)
            if clean_callable_param_indices is not None:
                param_uses_clean_callable = param_index in clean_callable_param_indices
            else:
                param_uses_clean_callable = clean_callable_params
            transfer_callable_ownership = isinstance(param_type, HirFuncType) and (
                not param_uses_clean_callable or getattr(arg_var, "callable_abi", None) == "clean"
            )
            materialized_args.append(
                self._materialize_owned_subscript_source(
                    arg_var,
                    getattr(arg_expr, "resolved_type", None) or getattr(arg_expr, "type", None),
                    transfer_callable_ownership=transfer_callable_ownership,
                    transfer_tuple_ownership=isinstance(param_type, HirTupleType),
                )
            )
        return materialized_args

    def _call_param_type_at(self, params: list, param_index: int):
        if param_index < 0 or param_index >= len(params):
            return None
        param = params[param_index]
        if hasattr(param, "type_annotation"):
            return self._canonical_type(param.type_annotation)
        return self._canonical_type(param)

    def _call_has_runtime_kwargs_unpack(self, call: HirCall) -> bool:
        return bool(getattr(call, "_runtime_kwarg_sources", None) or getattr(call, "kw_unpack_args", None))

    def _call_result_static_targets(self, expr: HirCall, resolved_func: HirFunction | None) -> list[HirFunction]:
        if self._call_has_runtime_kwargs_unpack(expr):
            return []
        targets = self._call_target_functions(expr)
        if targets:
            return targets
        if isinstance(resolved_func, HirFunction):
            return [resolved_func]
        return []

    def _call_result_targets_all_return(self, targets: list[HirFunction], predicate) -> bool:
        return bool(targets) and all(predicate(target) for target in targets)

    def _prepare_zero_cost_legacy_call_bridge(
        self,
        func: HirFunction | None,
        callee_name: str,
        args: list,
    ) -> ExceptionStateSlots | None:
        if not self._uses_zero_cost_exceptions() or self._exc_state is not None:
            return None
        if not self._call_site_should_use_explicit_exception_abi(func, callee_name):
            return None
        state = self._alloc_exception_state("legacy_call_exc_state")
        append_exception_state_args(args, state)
        return state

    def _prepare_explicit_state_clean_call_bridge(
        self,
        func: HirFunction | None,
    ) -> ExceptionStateSlots | None:
        if self._exc_state is None or not isinstance(func, HirFunction):
            return None
        if self._current_func is None or not uses_explicit_exception_state_abi(self._current_func):
            return None
        if self._call_site_should_use_explicit_exception_abi(func, self._lowered_function_name(func)):
            return None
        if not self._function_may_unwind_in_zero_cost_context(func, set()):
            return None
        return self._exc_state

    def _emit_call_with_explicit_state_clean_bridge(
        self,
        *,
        callee: MirOperand,
        args: list,
        dest,
        return_type,
        state: ExceptionStateSlots,
    ) -> None:
        mf = self._current_func
        landing_block = mf.new_block("clean_call_exception_landing")
        landing_pad = MirLandingPad(
            label=landing_block.label,
            cleanup=True,
            catches=[MirCatchClause(type_name=None, type_id=None, target_label=landing_block.label)],
        )
        landing_pad.result = MirVar(name=f"%{landing_block.label}_lp")
        mf.locals.append(landing_pad.result)
        mf.landing_blocks[landing_block.label] = landing_pad
        if mf.personality is None:
            mf.personality = DEFAULT_EH_PERSONALITY

        self._emit_call_or_invoke(
            callee=callee,
            args=args,
            dest=dest,
            return_type=return_type,
            unwind_label=landing_block.label,
        )
        normal_block = self._current_block
        check_block = mf.new_block("clean_call_exception_check")

        caught_exception = mf.new_var(f"{landing_block.label}_exception")
        caught_exception.type = HirUrefType()
        type_id = mf.new_var(f"{landing_block.label}_type")
        type_id.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        message_ptr = mf.new_var(f"{landing_block.label}_message_ptr")
        message_ptr.type = HirUrefType()
        message_len = mf.new_var(f"{landing_block.label}_message_len")
        message_len.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        payload = mf.new_var(f"{landing_block.label}_payload")
        payload.type = HirUrefType()
        message = mf.new_var(f"{landing_block.label}_message")
        message.type = HirPrimitiveType(kind=PrimitiveKind.STR)
        mf.locals.extend([caught_exception, type_id, message_ptr, message_len, payload, message])

        self._current_block = landing_block
        landing_block.instructions.extend([
            MirBeginCatchInstr(landing_pad=landing_pad.result, dest=caught_exception),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.TYPE_ID,
                dest=type_id,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.MESSAGE_PTR,
                dest=message_ptr,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.MESSAGE_LEN,
                dest=message_len,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.PAYLOAD,
                dest=payload,
            ),
            MirBuildStrValueInstr(ptr=message_ptr, length=message_len, dest=message),
        ])
        self._store_exception_values(
            state,
            exception_state_values(
                type_id=type_id,
                message=message,
                payload=payload,
                payload_class_name=None,
            ),
            flag_name="clean_call_exc_on",
        )
        landing_block.instructions.append(MirEndCatchInstr())
        landing_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=check_block.label),
        )

        self._current_block = check_block
        self._emit_exception_check_after_call()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
        self._current_block = normal_block

    def _emit_call_with_zero_cost_legacy_bridge(
        self,
        *,
        callee: MirOperand,
        args: list,
        dest,
        return_type,
        state: ExceptionStateSlots,
        unwind_label: str | None = None,
    ) -> None:
        self._emit_call_or_invoke(
            callee=callee,
            args=args,
            dest=dest,
            return_type=return_type,
            unwind_label=unwind_label,
            may_unwind_for_cleanup=True,
        )
        self._emit_zero_cost_legacy_call_exception_bridge(state, unwind_label=unwind_label)

    def _emit_zero_cost_legacy_call_exception_bridge(
        self,
        state: ExceptionStateSlots,
        *,
        unwind_label: str | None = None,
    ) -> None:
        """Turn a legacy explicit-ABI call result into a zero-cost throw edge."""

        if self._current_block.terminator is not None:
            return
        mf = self._current_func
        flag_value = self._load_int64(state.flag, "legacy_call_exc_flag")
        has_exception = mf.new_var("legacy_call_has_exception")
        has_exception.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_NE,
            dest=has_exception,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(kind="const", value=0),
        ))

        throw_block = mf.new_block("legacy_call_exception")
        normal_block = mf.new_block("legacy_call_no_exception")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_exception),
            rhs=MirOperand(kind="const", value=(throw_block.label, normal_block.label)),
        )

        self._current_block = throw_block
        active_unwind_label = unwind_label
        if active_unwind_label is None:
            active_unwind_label = getattr(self, "_active_zero_cost_catch_cleanup_label", lambda: None)()
        if active_unwind_label is None:
            active_unwind_label = self._active_zero_cost_unwind_label()
        if active_unwind_label is None:
            self._emit_pending_destructors()
            self._emit_constructor_initialized_fields_cleanup()
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.THROW,
                    lhs=MirOperand(kind="var", value=state.object),
                )
        else:
            self._emit_current_scope_cleanups_for_exception()
            if self._current_block.terminator is None:
                self._current_block.terminator = MirThrowTerminator(
                    exception_object=state.object,
                    unwind_label=active_unwind_label,
                )

        self._current_block = normal_block

    def _lower_call_unpack_temps(self, expr: HirCall) -> None:
        for temp in getattr(expr, "_unpack_temps", []) or []:
            self._lower_var_decl(temp)

    def _lower_explicit_deref_call(self, expr: HirCall):
        if expr.args or expr.kwargs:
            return None
        if isinstance(expr.callee, HirNameRef) and isinstance(expr.callee.resolved_def, (HirFunction, HirClass)):
            return None
        if not isinstance(self._canonical_type(expr.callee.resolved_type), (HirRefType, HirCrefType)):
            return None
        ref_var, _ = self._lower_expr(expr.callee)
        ref_type = self._canonical_type(expr.callee.resolved_type)
        inner_type = self._canonical_type(ref_type.inner)
        if isinstance(inner_type, HirUnresolvedType) and inner_type.name in getattr(self, "_class_fields", {}):
            ref_var.type = inner_type
            ref_var.type_hint = inner_type.name
            return ref_var, expr.resolved_type
        v = self._current_func.new_var("deref")
        v.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=v,
            lhs=MirOperand(kind='var', value=ref_var),
        ))
        return v, expr.resolved_type

    def _append_exception_abi_args_for_call(self, func: HirFunction | None, callee_name: str, args: list) -> bool:
        if not self._should_use_exception_abi_for_call(func, callee_name):
            return False
        return append_exception_state_args(args, self._exc_state)

    def _should_use_exception_abi_for_call(self, func: HirFunction | None, callee_name: str) -> bool:
        if self._exc_state is None:
            return False
        lowered_name = self._lowered_function_name(func) if func is not None else callee_name
        return self._call_site_should_use_explicit_exception_abi(func, lowered_name)

    def _emit_zero_cost_invoke_call(
        self,
        *,
        callee: MirOperand,
        args: list,
        dest,
        return_type,
        unwind_label: str,
        normal_label_prefix: str = "invoke_normal",
    ):
        """Emit a zero-cost EH invoke and continue lowering in its normal block."""

        if self._current_func is None or self._current_block is None:
            raise RuntimeError("Cannot emit invoke outside an active MIR function")
        if self._current_block.terminator is not None:
            raise RuntimeError("Cannot emit invoke from an already terminated block")

        normal_block = self._current_func.new_block(normal_label_prefix)
        self._current_block.terminator = MirInvokeTerminator(
            callee=callee,
            args=tuple(args),
            normal_label=normal_block.label,
            unwind_label=unwind_label,
            dest=dest,
            return_type=return_type,
        )
        self._current_block = normal_block
        return normal_block

    def _emit_call_or_invoke(
        self,
        *,
        callee: MirOperand,
        args: list,
        dest,
        return_type,
        unwind_label: str | None = None,
        may_unwind_for_cleanup: bool = False,
    ) -> bool:
        if unwind_label is None:
            unwind_label = self._active_zero_cost_call_unwind_label()
        if unwind_label is None and may_unwind_for_cleanup:
            unwind_label = self._zero_cost_function_cleanup_unwind_label()
        if unwind_label is None:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL,
                dest=dest,
                lhs=callee,
                rhs=MirOperand(kind="const", value=args),
            ))
            return False
        self._emit_zero_cost_invoke_call(
            callee=callee,
            args=args,
            dest=dest,
            return_type=return_type,
            unwind_label=unwind_label,
        )
        return True

    def _active_zero_cost_call_unwind_label(self) -> str | None:
        catch_cleanup_label = getattr(self, "_active_zero_cost_catch_cleanup_label", lambda: None)()
        if catch_cleanup_label is not None:
            return self._zero_cost_scope_cleanup_rethrow_unwind_label(catch_cleanup_label)
        active_unwind_label = self._active_zero_cost_unwind_label()
        if active_unwind_label is None:
            return None
        if getattr(self, "_active_zero_cost_region_handles_scope_cleanup", lambda: False)():
            return active_unwind_label
        return self._zero_cost_scope_cleanup_rethrow_unwind_label(active_unwind_label)

    def _call_may_unwind_for_function_cleanup(
        self,
        resolved_func: HirFunction | None,
        uses_exception_abi: bool,
    ) -> bool:
        if uses_exception_abi or not isinstance(resolved_func, HirFunction):
            return False
        if self._active_zero_cost_unwind_label() is not None:
            return False
        if getattr(self, "_active_zero_cost_catch_cleanup_label", lambda: None)() is not None:
            return False
        if not self._zero_cost_function_needs_cleanup():
            return False
        return self._function_may_unwind_in_zero_cost_context(resolved_func, set())

    def _clean_callable_call_may_unwind_for_function_cleanup(self, clean_callable_call: bool) -> bool:
        if not clean_callable_call:
            return False
        if self._active_zero_cost_unwind_label() is not None:
            return False
        if getattr(self, "_active_zero_cost_catch_cleanup_label", lambda: None)() is not None:
            return False
        return self._zero_cost_function_needs_cleanup()
