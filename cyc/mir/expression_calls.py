"""MIR lowering for function and method call expressions."""

from __future__ import annotations

from cyc.hir.nodes import *
from cyc.mir.exception_abi import append_exception_state_args, method_uses_exception_abi
from cyc.mir.ir import MirInstr, MirOperand, Opcode


class CallExpressionLoweringMixin:
    """Lower direct calls, method calls, constructors, and call-like deref."""

    def _lower_call_expr(self, expr: HirCall):
        # Check for dereference: x() with no args
        if len(expr.args) == 0 and isinstance(expr.callee, HirNameRef):
            if expr.callee.resolved_def and isinstance(expr.callee.resolved_def, (HirFunction, HirClass)):
                pass
            else:
                ref_var, _ = self._lower_expr(expr.callee)
                v = self._current_func.new_var("deref")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LOAD, dest=v,
                    lhs=MirOperand(kind='var', value=ref_var),
                ))
                return v, None

        if isinstance(expr.callee, HirAttr):
            if getattr(expr, "_variant_method_cases", None):
                return self._lower_variant_method_call(expr)
            dict_view = self._lower_dict_view_expr(expr)
            if dict_view is not None:
                return dict_view
            if getattr(expr, 'resolved_func', None) is not None and isinstance(expr.callee.obj, HirNameRef) and isinstance(expr.callee.obj.resolved_def, HirModule):
                lowered_args = []
                for arg in expr.args:
                    av, _ = self._lower_expr(arg)
                    lowered_args.append(av)
                callee_name = expr.resolved_func.name
                uses_exception_abi = self._append_exception_abi_args_for_call(
                    expr.resolved_func,
                    callee_name,
                    lowered_args,
                )
                v = self._current_func.new_var("call")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.CALL, dest=v,
                    lhs=MirOperand(kind='const', value=callee_name),
                    rhs=MirOperand(kind='const', value=lowered_args),
                ))
                if uses_exception_abi:
                    self._emit_exception_check_after_call()
                return v, expr.resolved_type

            obj = expr.callee.obj
            method_name = expr.callee.name
            if isinstance(getattr(obj, "resolved_type", None), HirVrefType):
                obj_var, _ = self._lower_expr(obj)
                resolved_method = getattr(expr, 'resolved_func', None)
                if resolved_method is None:
                    raise NotImplementedError(f"unresolved vref method call: {method_name}")
                method_args = self._complete_call_args(resolved_method, list(expr.args), expr.kwargs, skip_self=True)
                lowered_args = []
                for arg in method_args:
                    av, _ = self._lower_expr(arg)
                    lowered_args.append(av)
                uses_exception_abi = self._exc_state is not None
                meta = {
                    "method": resolved_method,
                    "args": lowered_args,
                }
                if uses_exception_abi:
                    meta["exception_state"] = self._exc_state
                v = self._current_func.new_var("vcall")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.VREF_CALL,
                    dest=v,
                    lhs=MirOperand(kind='var', value=obj_var),
                    rhs=MirOperand(kind='const', value=meta),
                ))
                if uses_exception_abi:
                    self._emit_exception_check_after_call()
                return v, expr.resolved_type

            primitive_target = self._primitive_method_target(obj.resolved_type, method_name)
            if primitive_target is not False:
                obj_var, _ = self._lower_expr(obj)
                if primitive_target is None:
                    return obj_var, expr.resolved_type
                v = self._current_func.new_var("method")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.CALL, dest=v,
                    lhs=MirOperand(kind='const', value=primitive_target),
                    rhs=MirOperand(kind='const', value=[obj_var]),
                ))
                return v, expr.resolved_type

            if isinstance(self._canonical_type(obj.resolved_type), HirListType) and method_name == 'append':
                obj_var, _ = self._lower_expr(obj)
                value_var, _ = self._lower_expr(expr.args[0])
                list_type = self._canonical_type(obj.resolved_type)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LIST_APPEND,
                    lhs=MirOperand(kind='var', value=obj_var),
                    rhs=MirOperand(kind='const', value={
                        "elem_type": list_type.inner,
                        "value": value_var,
                    }),
                ))
                v = self._current_func.new_var("list_append")
                v.type = expr.resolved_type
                return v, expr.resolved_type

            if isinstance(self._canonical_type(obj.resolved_type), HirSetType) and method_name == 'add':
                obj_var, _ = self._lower_expr(obj)
                value_var, _ = self._lower_expr(expr.args[0])
                set_type = self._canonical_type(obj.resolved_type)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.SET_ADD,
                    lhs=MirOperand(kind='var', value=obj_var),
                    rhs=MirOperand(kind='const', value={
                        "elem_type": set_type.inner,
                        "value": value_var,
                    }),
                ))
                v = self._current_func.new_var("set_add")
                v.type = expr.resolved_type
                return v, expr.resolved_type

            if isinstance(self._canonical_type(obj.resolved_type), (HirDictType, HirSetType)) and method_name == 'contains':
                obj_var, _ = self._lower_expr(obj)
                key_var, _ = self._lower_expr(expr.args[0])
                collection_type = self._canonical_type(obj.resolved_type)
                v = self._current_func.new_var("contains")
                v.type = expr.resolved_type
                if isinstance(collection_type, HirDictType):
                    opcode = Opcode.DICT_CONTAINS
                    meta = {"key_type": collection_type.key, "key": key_var}
                else:
                    opcode = Opcode.SET_CONTAINS
                    meta = {"elem_type": collection_type.inner, "value": key_var}
                self._current_block.instructions.append(MirInstr(
                    opcode=opcode,
                    dest=v,
                    lhs=MirOperand(kind='var', value=obj_var),
                    rhs=MirOperand(kind='const', value=meta),
                ))
                return v, expr.resolved_type

            if isinstance(self._canonical_type(obj.resolved_type), (HirDictType, HirSetType)) and method_name == 'remove':
                obj_var, _ = self._lower_expr(obj)
                key_var, _ = self._lower_expr(expr.args[0])
                collection_type = self._canonical_type(obj.resolved_type)
                v = self._current_func.new_var("remove")
                v.type = expr.resolved_type
                if isinstance(collection_type, HirDictType):
                    opcode = Opcode.DICT_REMOVE
                    meta = {
                        "key_type": collection_type.key,
                        "value_type": collection_type.value,
                        "key": key_var,
                    }
                else:
                    opcode = Opcode.SET_REMOVE
                    meta = {"elem_type": collection_type.inner, "value": key_var}
                self._current_block.instructions.append(MirInstr(
                    opcode=opcode,
                    dest=v,
                    lhs=MirOperand(kind='var', value=obj_var),
                    rhs=MirOperand(kind='const', value=meta),
                ))
                return v, expr.resolved_type

            if getattr(expr, "_cref_method_receiver", None) is not None:
                obj_var, _ = self._lower_expr(expr._cref_method_receiver)
            else:
                obj_var, _ = self._lower_expr(obj)
            resolved_method = getattr(expr, 'resolved_func', None)
            cls_name = getattr(resolved_method, '_owner_class_name', None) or self._class_hint_for_expr(obj)
            if not cls_name:
                raise NotImplementedError(f"method call on non-class object: {method_name}")
            if resolved_method is not None:
                owner_cls_name = getattr(resolved_method, '_owner_class_name', cls_name)
                mangled = resolved_method.name if resolved_method.name.startswith(f"{owner_cls_name}__") else f"{owner_cls_name}__{resolved_method.name}"
            else:
                owner_cls_name = cls_name
                mangled = f"{cls_name}__{method_name}"
            if mangled not in self._class_methods.get(owner_cls_name, set()):
                raise NotImplementedError(f"unknown method {cls_name}.{method_name}")
            lowered_args = [obj_var]
            method_args = list(expr.args)
            if resolved_method is not None:
                method_args = self._complete_call_args(resolved_method, method_args, expr.kwargs, skip_self=True)
            for arg in method_args:
                av, _ = self._lower_expr(arg)
                lowered_args.append(av)
            uses_exception_abi = self._append_exception_abi_args_for_call(
                resolved_method,
                mangled,
                lowered_args,
            )
            v = self._current_func.new_var("call")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL, dest=v,
                lhs=MirOperand(kind='const', value=mangled),
                rhs=MirOperand(kind='const', value=lowered_args),
            ))
            if uses_exception_abi:
                self._emit_exception_check_after_call()
            return v, expr.resolved_type
    
        callee_name = "unknown"
        resolved_func = None
        if isinstance(expr.callee, HirNameRef):
            callee_name = expr.callee.name
        
            # Grounded extern calls
            if self._grounding.is_function(callee_name):
                return self._emit_grounded_call(callee_name, expr.args), None

            if callee_name == 'len':
                v = self._current_func.new_var("list_len")
                v.type = expr.resolved_type
                arg_type = self._canonical_type(expr.args[0].resolved_type)
                if isinstance(arg_type, HirArrayType):
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.ADD,
                        dest=v,
                        lhs=MirOperand(kind='const', value=self._array_size(arg_type), type=expr.resolved_type),
                        rhs=MirOperand(kind='const', value=0, type=expr.resolved_type),
                    ))
                    return v, expr.resolved_type
                if isinstance(arg_type, HirTupleType):
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.ADD,
                        dest=v,
                        lhs=MirOperand(kind='const', value=len(arg_type.elements), type=expr.resolved_type),
                        rhs=MirOperand(kind='const', value=0, type=expr.resolved_type),
                    ))
                    return v, expr.resolved_type
                if self._is_dict_view_type(arg_type):
                    dict_var = self._lower_dict_view_source(expr.args[0])
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.DICT_LEN,
                        dest=v,
                        lhs=MirOperand(kind='var', value=dict_var),
                    ))
                    return v, expr.resolved_type
                obj_var, _ = self._lower_expr(expr.args[0])
                if getattr(expr, 'resolved_func', None) is not None:
                    len_method = expr.resolved_func
                    self._emit_sequence_protocol_method_call(obj_var, len_method, [], v)
                    return v, expr.resolved_type
                if isinstance(arg_type, HirDictType):
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.DICT_LEN,
                        dest=v,
                        lhs=MirOperand(kind='var', value=obj_var),
                    ))
                    return v, expr.resolved_type
                if isinstance(arg_type, HirSetType):
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.SET_LEN,
                        dest=v,
                        lhs=MirOperand(kind='var', value=obj_var),
                    ))
                    return v, expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LIST_LEN,
                    dest=v,
                    lhs=MirOperand(kind='var', value=obj_var),
                ))
                return v, expr.resolved_type

            if callee_name == 'iter':
                obj_var, _ = self._lower_expr(expr.args[0])
                iter_method = getattr(expr, 'resolved_func', None)
                if iter_method is None:
                    raise NotImplementedError("unresolved iter(...) protocol call")
                v = self._current_func.new_var("iter")
                v.type = expr.resolved_type
                self._emit_sequence_protocol_method_call(obj_var, iter_method, [], v)
                return v, expr.resolved_type

            # Constructor call in expression context: Vec(args)
            if expr.callee.resolved_def and isinstance(expr.callee.resolved_def, HirClass):
                class_name = callee_name
                struct_var = self._current_func.new_var(f"{class_name}_ctor")
                struct_var.type = expr.resolved_type
                struct_var.type_hint = class_name
                self._cleanup_vars.append(("class", struct_var.name, class_name))
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.ALLOCA, dest=struct_var,
                ))
                mangled = f"{class_name}____init__"
                ctor_args = [struct_var]
                for arg in expr.args:
                    av, _ = self._lower_expr(arg)
                    ctor_args.append(av)
                call_v = self._current_func.new_var("ctorcall")
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.CALL, dest=call_v,
                    lhs=MirOperand(kind='const', value=mangled),
                    rhs=MirOperand(kind='const', value=ctor_args),
                ))
                return struct_var, None
        
            if expr.callee.resolved_def and isinstance(expr.callee.resolved_def, HirVarDecl):
                var_decl = expr.callee.resolved_def
                if var_decl.initializer and isinstance(var_decl.initializer, HirNameRef):
                    callee_name = var_decl.initializer.name
                    if var_decl.initializer.resolved_def and isinstance(var_decl.initializer.resolved_def, HirFunction):
                        resolved_func = var_decl.initializer.resolved_def
            elif expr.callee.resolved_def and isinstance(expr.callee.resolved_def, HirFunction):
                resolved_func = expr.callee.resolved_def
        if getattr(expr, 'resolved_func', None) is not None:
            resolved_func = expr.resolved_func
            callee_name = resolved_func.name
    
        # Build args with captured variables
        args = list(expr.args)
        if resolved_func and expr.kwargs:
            args = self._complete_call_args(resolved_func, args, expr.kwargs)
        if resolved_func and hasattr(resolved_func, 'captured_vars'):
            for captured in resolved_func.captured_vars:
                # Add the captured variable's value from the current scope
                args.append(HirNameRef(name=captured.name))
    
        if resolved_func and len(args) < len(resolved_func.params):
            args = self._complete_call_args(resolved_func, args, {})
    
        lowered_args = []
        for arg in args:
            av, _ = self._lower_expr(arg)
            lowered_args.append(av)
        uses_exception_abi = self._append_exception_abi_args_for_call(
            resolved_func,
            callee_name,
            lowered_args,
        )
    
        v = self._current_func.new_var("call")
        v.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL, dest=v,
            lhs=MirOperand(kind='const', value=callee_name),
            rhs=MirOperand(kind='const', value=lowered_args),
        ))
        if uses_exception_abi:
            self._emit_exception_check_after_call()
        return v, expr.resolved_type

    def _append_exception_abi_args_for_call(self, func: HirFunction | None, callee_name: str, args: list) -> bool:
        if not self._should_use_exception_abi_for_call(func, callee_name):
            return False
        return append_exception_state_args(args, self._exc_state)

    def _should_use_exception_abi_for_call(self, func: HirFunction | None, callee_name: str) -> bool:
        if self._exc_state is None:
            return False
        if callee_name in getattr(self, "_exception_abi_function_names", set()):
            return True
        if func is not None:
            if func.name == "main":
                return False
            if getattr(func, "_owner_class_name", None):
                return method_uses_exception_abi(func)
            if func.params and func.params[0].name == "self":
                return method_uses_exception_abi(func)
            return func.name in getattr(self, "_exception_abi_function_names", set())
        return False
