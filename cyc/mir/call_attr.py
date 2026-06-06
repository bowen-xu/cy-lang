"""MIR lowering for attribute-style call expressions."""

from __future__ import annotations

from cyc.hir.class_layout import class_base_field_offset
from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import *
from cyc.mir.ir import MirInstr, MirOperand, Opcode


class AttributeCallLoweringMixin:
    """Lower module-qualified calls, methods, container methods, and vref calls."""

    def _lower_attr_call_expr(self, expr: HirCall):
        if getattr(expr, "_class_staticmethod_call", False):
            return self._lower_class_staticmethod_call(expr)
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
            opcode=Opcode.CALL,
            dest=v,
            lhs=MirOperand(kind='const', value=callee_name),
            rhs=MirOperand(kind='const', value=lowered_args),
        ))
        if uses_exception_abi:
            self._emit_exception_check_after_call()
        return v, expr.resolved_type

    def _lower_class_staticmethod_call(self, expr: HirCall):
        resolved_method = getattr(expr, "resolved_func", None)
        if resolved_method is None:
            raise NotImplementedError(f"unresolved staticmethod call: {expr.callee.name}")
        owner_cls_name = getattr(resolved_method, "_owner_class_name", None)
        if owner_cls_name is None:
            raise NotImplementedError(f"staticmethod without owner class: {expr.callee.name}")
        mangled = (
            resolved_method.name
            if resolved_method.name.startswith(f"{owner_cls_name}__")
            else f"{owner_cls_name}__{resolved_method.name}"
        )
        method_args = self._complete_call_args(resolved_method, list(expr.args), expr.kwargs)
        lowered_args = []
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
            opcode=Opcode.CALL,
            dest=v,
            lhs=MirOperand(kind="const", value=mangled),
            rhs=MirOperand(kind="const", value=lowered_args),
        ))
        if uses_exception_abi:
            self._emit_exception_check_after_call()
        return v, expr.resolved_type

    def _lower_vref_method_call(self, expr: HirCall, obj, method_name: str):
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
            value_var, _ = self._lower_expr(expr.args[0])
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LIST_APPEND,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={
                    "elem_type": obj_type.inner,
                    "value": value_var,
                }),
            ))
            v = self._current_func.new_var("list_append")
            v.type = expr.resolved_type
            return v, expr.resolved_type

        if isinstance(obj_type, HirSetType) and method_name == 'add':
            obj_var, _ = self._lower_expr(obj)
            value_var, _ = self._lower_expr(expr.args[0])
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.SET_ADD,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={
                    "elem_type": obj_type.inner,
                    "value": value_var,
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
            raise NotImplementedError(f"method call on non-class object: {method_name}")
        if resolved_method is not None:
            owner_cls_name = getattr(resolved_method, '_owner_class_name', receiver_cls_name)
            mangled = resolved_method.name if resolved_method.name.startswith(f"{owner_cls_name}__") else f"{owner_cls_name}__{resolved_method.name}"
        else:
            owner_cls_name = receiver_cls_name
            mangled = f"{receiver_cls_name}__{method_name}"
        if mangled not in self._class_methods.get(owner_cls_name, set()):
            raise NotImplementedError(f"unknown method {receiver_cls_name}.{method_name}")
        binds_receiver = self._method_binds_receiver(resolved_method)
        lowered_args = []
        if binds_receiver:
            obj_var = self._adjust_method_receiver_to_owner(obj_var, receiver_cls_name, owner_cls_name)
            lowered_args.append(obj_var)
        method_args = list(expr.args)
        if resolved_method is not None:
            method_args = self._complete_call_args(resolved_method, method_args, expr.kwargs, skip_self=binds_receiver)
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
            opcode=Opcode.CALL,
            dest=v,
            lhs=MirOperand(kind='const', value=mangled),
            rhs=MirOperand(kind='const', value=lowered_args),
        ))
        if uses_exception_abi:
            self._emit_exception_check_after_call()
        return v, expr.resolved_type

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
