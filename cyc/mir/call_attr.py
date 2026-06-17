"""MIR lowering for attribute-style call expressions."""

from __future__ import annotations

from cyc.hir.class_layout import class_base_field_offset, class_linearization
from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import *
from cyc.mir.exception_abi import uses_explicit_exception_state_abi
from cyc.mir.ir import MirInstr, MirOperand, Opcode


class AttributeCallLoweringMixin:
    """Lower module-qualified calls, methods, container methods, and vref calls."""

    def _lower_attr_call_expr(self, expr: HirCall):
        if getattr(expr, "_class_staticmethod_call", False):
            return self._lower_class_staticmethod_call(expr)
        if getattr(expr, "_type_object_static_method_cases", None):
            return self._lower_type_object_static_method_call(expr)
        if getattr(expr, "_variant_method_cases", None):
            return self._lower_variant_method_call(expr)
        dict_view = self._lower_dict_view_expr(expr)
        if dict_view is not None:
            return dict_view
        if (
            getattr(expr, 'resolved_func', None) is not None
            and isinstance(expr.callee.obj, HirNameRef)
            and isinstance(expr.callee.obj.resolved_def, HirModule)
        ):
            return self._lower_module_attr_call(expr)

        obj = expr.callee.obj
        method_name = expr.callee.name
        if isinstance(getattr(obj, "resolved_type", None), HirVrefType):
            return self._lower_vref_method_call(expr, obj, method_name)

        primitive_call = self._lower_primitive_method_call(expr, obj, method_name)
        if primitive_call is not None:
            return primitive_call

        collection_call = self._lower_collection_method_call(expr, obj, method_name)
        if collection_call is not None:
            return collection_call

        contains_call = self._lower_builtin_contains_method_call(expr)
        if contains_call is not None:
            return contains_call

        return self._lower_class_method_call(expr, obj, method_name)

    def _lower_module_attr_call(self, expr: HirCall):
        call_args = list(expr.args)
        if expr.resolved_func is not None:
            call_args = self._complete_call_args(expr.resolved_func, call_args, expr.kwargs)
        lowered_args = self._lower_attr_call_args_with_callable_abi(
            call_args,
            expr.resolved_func,
        )
        lowered_args = self._materialize_owned_attr_call_args(
            lowered_args,
            call_args,
            expr.resolved_func,
        )
        callee_name = self._external_dependency_abi_function_name(expr.resolved_func, expr.resolved_func.name)
        v = self._current_func.new_var("call")
        v.type = expr.resolved_type
        self._mark_attr_call_callable_return_abi(v, expr.resolved_func)
        legacy_bridge_state = self._prepare_zero_cost_legacy_call_bridge(
            expr.resolved_func,
            callee_name,
            lowered_args,
        )
        if legacy_bridge_state is not None:
            self._emit_call_with_zero_cost_legacy_bridge(
                callee=MirOperand(kind='const', value=callee_name),
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                state=legacy_bridge_state,
            )
            return v, expr.resolved_type
        explicit_clean_bridge_state = getattr(
            self,
            "_prepare_explicit_state_clean_call_bridge",
            lambda _func: None,
        )(expr.resolved_func)
        if explicit_clean_bridge_state is not None:
            self._emit_call_with_explicit_state_clean_bridge(
                callee=MirOperand(kind='const', value=callee_name),
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                state=explicit_clean_bridge_state,
            )
            return v, expr.resolved_type
        uses_exception_abi = self._append_exception_abi_args_for_call(
            expr.resolved_func,
            callee_name,
            lowered_args,
        )
        emitted_invoke = self._emit_call_or_invoke(
            callee=MirOperand(kind='const', value=callee_name),
            args=lowered_args,
            dest=v,
            return_type=expr.resolved_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(expr.resolved_func, uses_exception_abi),
        )
        if uses_exception_abi and not emitted_invoke:
            self._emit_exception_check_after_call()
        return v, expr.resolved_type

    def _lower_class_staticmethod_call(self, expr: HirCall):
        resolved_method = getattr(expr, "resolved_func", None)
        if resolved_method is None:
            raise NotImplementedError(f"unresolved staticmethod call: {expr.callee.name}")
        owner_cls_name = getattr(resolved_method, "_owner_class_name", None)
        if owner_cls_name is None and isinstance(expr.callee.obj, HirNameRef):
            target = expr.callee.obj.resolved_def
            if isinstance(target, HirVarDecl) and isinstance(getattr(target, "_class_alias", None), HirClass):
                target = target._class_alias
            if isinstance(target, HirClass):
                owner_cls_name = target.name
        if owner_cls_name is None:
            raise NotImplementedError(f"staticmethod without owner class: {expr.callee.name}")
        mangled = (
            resolved_method.name
            if resolved_method.name.startswith(f"{owner_cls_name}__")
            else f"{owner_cls_name}__{resolved_method.name}"
        )
        mangled = self._external_dependency_abi_function_name(resolved_method, mangled)
        method_args = self._complete_call_args(resolved_method, list(expr.args), expr.kwargs)
        lowered_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            resolved_method,
        )
        lowered_args = self._materialize_owned_attr_call_args(
            lowered_args,
            method_args,
            resolved_method,
        )
        v = self._current_func.new_var("call")
        v.type = expr.resolved_type
        self._mark_attr_call_callable_return_abi(v, resolved_method)
        legacy_bridge_state = self._prepare_zero_cost_legacy_call_bridge(
            resolved_method,
            mangled,
            lowered_args,
        )
        if legacy_bridge_state is not None:
            self._emit_call_with_zero_cost_legacy_bridge(
                callee=MirOperand(kind="const", value=mangled),
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                state=legacy_bridge_state,
            )
            return v, expr.resolved_type
        explicit_clean_bridge_state = getattr(
            self,
            "_prepare_explicit_state_clean_call_bridge",
            lambda _func: None,
        )(resolved_method)
        if explicit_clean_bridge_state is not None:
            self._emit_call_with_explicit_state_clean_bridge(
                callee=MirOperand(kind="const", value=mangled),
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                state=explicit_clean_bridge_state,
            )
            return v, expr.resolved_type
        uses_exception_abi = self._append_exception_abi_args_for_call(
            resolved_method,
            mangled,
            lowered_args,
        )
        emitted_invoke = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=v,
            return_type=expr.resolved_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(resolved_method, uses_exception_abi),
        )
        if uses_exception_abi and not emitted_invoke:
            self._emit_exception_check_after_call()
        return v, expr.resolved_type

    def _lower_vref_method_call(self, expr: HirCall, obj, method_name: str):
        obj_var, _ = self._lower_expr(obj)
        resolved_method = getattr(expr, 'resolved_func', None)
        if resolved_method is None:
            raise NotImplementedError(f"unresolved vref method call: {method_name}")
        vref_call_can_use_clean_abi = self._vref_dynamic_call_can_use_clean_abi(expr)
        current_uses_explicit_abi = (
            self._current_func is not None
            and uses_explicit_exception_state_abi(self._current_func)
        )
        clean_vref_call = vref_call_can_use_clean_abi and not current_uses_explicit_abi
        explicit_clean_vref_bridge = (
            vref_call_can_use_clean_abi
            and current_uses_explicit_abi
            and self._exc_state is not None
        )
        use_clean_vref_slot = clean_vref_call or explicit_clean_vref_bridge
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
        uses_exception_abi = self._exc_state is not None and not use_clean_vref_slot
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
        if uses_exception_abi:
            meta["exception_state"] = self._exc_state
        v = self._current_func.new_var("vcall")
        v.type = expr.resolved_type
        active_unwind_label = self._active_zero_cost_call_unwind_label() if clean_vref_call else None
        cleanup_unwind_label = None
        if active_unwind_label is None and self._clean_vref_call_may_unwind_for_function_cleanup(clean_vref_call):
            cleanup_unwind_label = self._zero_cost_function_cleanup_unwind_label(force=True)
        clean_invoke_unwind_label = active_unwind_label or cleanup_unwind_label
        if clean_invoke_unwind_label is not None or explicit_clean_vref_bridge:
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
            if explicit_clean_vref_bridge:
                self._emit_call_with_explicit_state_clean_bridge(
                    callee=MirOperand(kind='var', value=fn_var),
                    args=[raw_obj, *lowered_args],
                    dest=v,
                    return_type=expr.resolved_type,
                    state=self._exc_state,
                )
                return v, expr.resolved_type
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
        if uses_exception_abi:
            self._emit_exception_check_after_call()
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

    def _lower_collection_method_call(self, expr: HirCall, obj, method_name: str):
        obj_type = self._canonical_type(obj.resolved_type)
        if isinstance(obj_type, HirListType) and method_name == 'append':
            obj_var, _ = self._lower_expr(obj)
            elem_callable_abi = getattr(obj_var, "list_elem_callable_abi", None)
            elem_tuple_elem_callable_abis = getattr(obj_var, "list_elem_tuple_elem_callable_abis", None)
            value_var, _ = self._lower_expr_with_callable_abi_context(
                expr.args[0],
                expected_type=obj_type.inner,
                allow_clean_callable=elem_callable_abi == "clean" or elem_tuple_elem_callable_abis is not None,
            )
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LIST_APPEND,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={
                    "elem_type": obj_type.inner,
                    "value": value_var,
                    "elem_callable_abi": elem_callable_abi,
                    "elem_tuple_elem_callable_abis": elem_tuple_elem_callable_abis,
                }),
            ))
            v = self._current_func.new_var("list_append")
            v.type = expr.resolved_type
            return v, expr.resolved_type

        if isinstance(obj_type, HirSetType) and method_name == 'add':
            obj_var, _ = self._lower_expr(obj)
            elem_callable_abi = getattr(obj_var, "set_elem_callable_abi", None)
            value_var, _ = self._lower_expr_with_callable_abi_context(
                expr.args[0],
                expected_type=obj_type.inner,
                allow_clean_callable=elem_callable_abi == "clean",
            )
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.SET_ADD,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={
                    "elem_type": obj_type.inner,
                    "value": value_var,
                    "elem_callable_abi": elem_callable_abi,
                }),
            ))
            v = self._current_func.new_var("set_add")
            v.type = expr.resolved_type
            return v, expr.resolved_type

        if isinstance(obj_type, (HirDictType, HirSetType)) and method_name == 'remove':
            obj_var, _ = self._lower_expr(obj)
            key_var, _ = self._lower_expr(expr.args[0])
            v = self._current_func.new_var("remove")
            v.type = expr.resolved_type
            if isinstance(obj_type, HirDictType):
                opcode = Opcode.DICT_REMOVE
                meta = {
                    "key_type": obj_type.key,
                    "value_type": obj_type.value,
                    "key": key_var,
                    "value_callable_abi": getattr(obj_var, "dict_value_callable_abi", None),
                }
            else:
                opcode = Opcode.SET_REMOVE
                meta = {"elem_type": obj_type.inner, "value": key_var}
            self._current_block.instructions.append(MirInstr(
                opcode=opcode,
                dest=v,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value=meta),
            ))
            return v, expr.resolved_type

        return None

    def _lower_class_method_call(self, expr: HirCall, obj, method_name: str):
        if getattr(expr, "_cref_method_receiver", None) is not None:
            obj_var, _ = self._lower_expr(expr._cref_method_receiver)
        else:
            obj_var, _ = self._lower_expr(obj)
        resolved_method = getattr(expr, 'resolved_func', None)
        receiver_cls_name = self._class_hint_for_expr(obj)
        if not receiver_cls_name:
            raise TypeError(f"method call on non-class object: {method_name}")
        if resolved_method is not None:
            owner_cls_name = (
                getattr(resolved_method, '_owner_class_name', None)
                or self._owner_class_name_for_resolved_method(receiver_cls_name, resolved_method)
                or receiver_cls_name
            )
            mangled = resolved_method.name if resolved_method.name.startswith(f"{owner_cls_name}__") else f"{owner_cls_name}__{resolved_method.name}"
        else:
            owner_cls_name = receiver_cls_name
            mangled = f"{receiver_cls_name}__{method_name}"
        unqualified_mangled = mangled
        if unqualified_mangled not in self._class_methods.get(owner_cls_name, set()):
            raise TypeError(f"unknown method {receiver_cls_name}.{method_name}")
        mangled = self._external_dependency_abi_function_name(resolved_method, mangled)
        binds_receiver = self._method_binds_receiver(resolved_method)
        lowered_args = []
        if binds_receiver:
            obj_var = self._adjust_method_receiver_to_owner(obj_var, receiver_cls_name, owner_cls_name)
            lowered_args.append(obj_var)
        method_args = list(expr.args)
        if resolved_method is not None:
            method_args = self._complete_call_args(resolved_method, method_args, expr.kwargs, skip_self=binds_receiver)
        lowered_method_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            resolved_method,
            param_offset=1 if binds_receiver else 0,
        )
        lowered_method_args = self._materialize_owned_attr_call_args(
            lowered_method_args,
            method_args,
            resolved_method,
            param_offset=1 if binds_receiver else 0,
        )
        lowered_args.extend(lowered_method_args)
        v = self._current_func.new_var("call")
        v.type = expr.resolved_type
        self._mark_attr_call_callable_return_abi(v, resolved_method)
        legacy_bridge_state = self._prepare_zero_cost_legacy_call_bridge(
            resolved_method,
            mangled,
            lowered_args,
        )
        if legacy_bridge_state is not None:
            self._emit_call_with_zero_cost_legacy_bridge(
                callee=MirOperand(kind='const', value=mangled),
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                state=legacy_bridge_state,
            )
            return v, expr.resolved_type
        explicit_clean_bridge_state = getattr(
            self,
            "_prepare_explicit_state_clean_call_bridge",
            lambda _func: None,
        )(resolved_method)
        if explicit_clean_bridge_state is not None:
            self._emit_call_with_explicit_state_clean_bridge(
                callee=MirOperand(kind='const', value=mangled),
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                state=explicit_clean_bridge_state,
            )
            return v, expr.resolved_type
        uses_exception_abi = self._append_exception_abi_args_for_call(
            resolved_method,
            mangled,
            lowered_args,
        )
        emitted_invoke = self._emit_call_or_invoke(
            callee=MirOperand(kind='const', value=mangled),
            args=lowered_args,
            dest=v,
            return_type=expr.resolved_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(resolved_method, uses_exception_abi),
        )
        if uses_exception_abi and not emitted_invoke:
            self._emit_exception_check_after_call()
        return v, expr.resolved_type

    def _owner_class_name_for_resolved_method(self, receiver_cls_name: str, method: HirFunction | None) -> str | None:
        if method is None:
            return None
        for cls in self._classes.values():
            if any(member is method for member in getattr(cls, "members", []) if isinstance(member, HirFunction)):
                return cls.name
        receiver_cls = self._classes.get(receiver_cls_name)
        if receiver_cls is None:
            return None
        source_name = method.source_name or method.name
        method_params = [
            param for param in getattr(method, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        for cls in reversed(class_linearization(receiver_cls, self._classes)):
            for member in getattr(cls, "members", []):
                if not isinstance(member, HirFunction):
                    continue
                if (member.source_name or member.name) != source_name:
                    continue
                member_params = [
                    param for param in getattr(member, "params", [])
                    if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
                ]
                if len(member_params) != len(method_params):
                    continue
                if all(
                    repr(self._canonical_type(getattr(left, "type_annotation", None)))
                    == repr(self._canonical_type(getattr(right, "type_annotation", None)))
                    for left, right in zip(member_params, method_params)
                ):
                    return cls.name
        return None

    def _lower_attr_call_args_with_callable_abi(
        self,
        args: list[HirExpression],
        resolved_func: HirFunction | None,
        *,
        param_offset: int = 0,
        allow_clean_callable_arg: bool | None = None,
        clean_callable_param_indices: set[int] | None = None,
        load_class_value_args: bool = False,
    ) -> list:
        params = list(getattr(resolved_func, "params", [])) if resolved_func is not None else []
        if allow_clean_callable_arg is None:
            allow_clean_callable_arg = self._call_site_uses_clean_value_param_abi(resolved_func)
        lowered = []
        for index, arg in enumerate(args):
            if getattr(arg, "_pass_lvalue_addr", False):
                av = self._lower_lvalue_addr(arg)
            else:
                param_index = index + param_offset
                expected_type = (
                    params[param_index].type_annotation
                    if param_index < len(params)
                    else getattr(arg, "resolved_type", None)
                )
                allow_clean = (
                    param_index in clean_callable_param_indices
                    if clean_callable_param_indices is not None
                    else allow_clean_callable_arg
                )
                av, _ = self._lower_expr_with_callable_abi_context(
                    arg,
                    expected_type=expected_type,
                    allow_clean_callable=allow_clean,
                )
                if load_class_value_args:
                    av = self._load_closed_class_value_arg(av, expected_type)
            lowered.append(av)
        return lowered

    def _materialize_owned_attr_call_args(
        self,
        lowered_args: list,
        arg_exprs: list,
        resolved_func: HirFunction | None,
        *,
        param_offset: int = 0,
        clean_callable_param_indices: set[int] | None = None,
    ) -> list:
        if not self._attr_call_needs_owned_arg_cleanup():
            return lowered_args
        return self._materialize_owned_call_args(
            lowered_args,
            arg_exprs,
            list(getattr(resolved_func, "params", [])) if resolved_func is not None else [],
            param_offset=param_offset,
            clean_callable_params=self._call_site_uses_clean_value_param_abi(resolved_func),
            clean_callable_param_indices=clean_callable_param_indices,
        )

    def _attr_call_needs_owned_arg_cleanup(self) -> bool:
        return (
            getattr(self, "_uses_zero_cost_exceptions", lambda: False)()
            and getattr(self, "_exc_state", None) is None
        )

    def _load_closed_class_value_arg(self, arg_var, expected_type):
        expected_type = self._canonical_type(expected_type)
        if not isinstance(expected_type, HirUnresolvedType):
            return arg_var
        if expected_type.name not in getattr(self, "_classes", {}):
            return arg_var
        if not getattr(arg_var, "type_hint", None):
            return arg_var
        loaded = self._current_func.new_var("class_arg")
        loaded.type = expected_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=loaded,
            lhs=MirOperand(kind="var", value=arg_var),
        ))
        return loaded

    def _mark_attr_call_callable_return_abi(self, result, resolved_func) -> None:
        result_type = self._canonical_type(getattr(result, "type", None))
        if not isinstance(resolved_func, HirFunction):
            return
        if isinstance(result_type, HirFuncType):
            result._callable_env_owned = True
            if self._function_returns_clean_callable_value(resolved_func):
                result.callable_abi = "clean"
            return
        if isinstance(result_type, HirListType):
            result._list_owned = True
            if self._function_returns_clean_callable_list_value(resolved_func):
                if isinstance(self._canonical_type(result_type.inner), HirFuncType):
                    result.list_elem_callable_abi = "clean"
                result.list_elem_list_elem_callable_abi = self._list_elem_list_elem_callable_abi_for_clean_signature(
                    result_type
                )
                result.list_elem_tuple_elem_callable_abis = self._list_elem_tuple_callable_abis_for_clean_signature(
                    result_type
                )
                if isinstance(self._canonical_type(result_type.inner), HirDictType):
                    result.list_elem_dict_value_callable_abi = self._dict_value_callable_abi_for_clean_signature(
                        result_type.inner
                    )
                result.list_elem_dict_value_list_elem_callable_abi = self._list_elem_dict_value_callable_abi_for_clean_signature(
                    result_type
                )
                result.list_elem_dict_value_tuple_elem_callable_abis = self._list_elem_dict_tuple_callable_abis_for_clean_signature(
                    result_type
                )
            return
        if isinstance(result_type, HirDictType):
            result._dict_owned = True
            if self._function_returns_clean_callable_dict_value(resolved_func):
                result.dict_value_callable_abi = self._dict_value_callable_abi_for_clean_signature(result_type)
                result.dict_value_list_elem_callable_abi = self._dict_value_list_elem_callable_abi_for_clean_signature(
                    result_type
                )
                result.dict_value_tuple_elem_callable_abis = self._dict_value_tuple_callable_abis_for_clean_signature(
                    result_type
                )
            return
        if isinstance(result_type, HirSetType):
            result._set_owned = True
            if self._function_returns_clean_callable_set_value(resolved_func):
                result.set_elem_callable_abi = "clean"
            return
        if isinstance(result_type, HirTupleType):
            result.tuple_elem_callable_abis = (
                self._tuple_type_callable_abis_for_clean_signature(result_type)
                if self._function_returns_clean_callable_tuple_value(resolved_func)
                else None
            )
            if self._tuple_needs_cleanup(result_type):
                result._tuple_env_owned = True
            return
        if self._tuple_needs_cleanup(result_type):
            result._tuple_env_owned = True

    def _method_binds_receiver(self, method) -> bool:
        return method is None or not decorators_mark_staticmethod(getattr(method, "decorator_calls", []))

    def _adjust_method_receiver_to_owner(self, obj_var, cls_name: str, owner_cls_name: str):
        if cls_name == owner_cls_name:
            return obj_var
        cls = getattr(self, "_classes", {}).get(cls_name)
        if cls is None or owner_cls_name not in getattr(self, "_class_fields", {}):
            return obj_var
        offset = class_base_field_offset(cls, owner_cls_name, self._classes)
        if offset is None:
            return obj_var
        if offset == 0:
            return obj_var
        receiver = self._current_func.new_var("base_receiver")
        receiver.type = HirUnresolvedType(name=owner_cls_name)
        receiver.type_hint = owner_cls_name
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.GEP,
            dest=receiver,
            lhs=MirOperand(kind="var", value=obj_var),
            rhs=MirOperand(kind="const", value=offset),
        ))
        return receiver
