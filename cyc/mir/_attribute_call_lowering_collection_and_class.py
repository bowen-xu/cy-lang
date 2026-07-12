"""Attribute call lowering 的 collection_and_class 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.symbol_identity import function_owner_symbol_name
from cyc.hir.type_identity import semantic_types_equal

from cyc.mir.call_attr import (
    HirCall,
    HirDictType,
    HirFunction,
    HirListType,
    HirSetType,
    MirInstr,
    MirOperand,
    Opcode,
    class_linearization,
)


class _AttributeCallLoweringCollectionAndClass:
    """封装属性调用的 collection_and_class 阶段。"""

    def _lower_collection_method_call(self, expr: HirCall, obj, method_name: str):
        obj_type = self._canonical_type(obj.resolved_type)
        if isinstance(obj_type, HirListType) and method_name == 'append':
            obj_var, _ = self._lower_expr(obj)
            list_callable_storage_abi = getattr(obj_var, "callable_storage_abi", None)
            elem_metadata = self._project_list_element_callable_metadata(obj_var, list_callable_storage_abi)
            value_var, _ = self._lower_expr_with_callable_abi_context(
                expr.args[0],
                expected_type=obj_type.inner,
                allow_clean_callable=(
                    any(value is not None for value in elem_metadata.values())
                    or self._type_can_use_clean_callable_storage_context(obj_type.inner)
                ),
            )
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LIST_APPEND,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={
                    "elem_type": obj_type.inner,
                    "value": value_var,
                    **elem_metadata,
                    "callable_storage_abi": list_callable_storage_abi,
                }),
            ))
            v = self._current_func.new_var("list_append")
            v.type = expr.resolved_type
            return v, expr.resolved_type

        if isinstance(obj_type, HirSetType) and method_name == 'add':
            obj_var, _ = self._lower_expr(obj)
            set_callable_storage_abi = getattr(obj_var, "callable_storage_abi", None)
            elem_metadata = self._project_set_element_callable_metadata(obj_var, set_callable_storage_abi)
            value_var, _ = self._lower_expr_with_callable_abi_context(
                expr.args[0],
                expected_type=obj_type.inner,
                allow_clean_callable=(
                    elem_metadata["elem_callable_abi"] == "clean"
                    or self._type_can_use_clean_callable_storage_context(obj_type.inner)
                ),
            )
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.SET_ADD,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={
                    "elem_type": obj_type.inner,
                    "value": value_var,
                    **elem_metadata,
                    "callable_storage_abi": set_callable_storage_abi,
                }),
            ))
            v = self._current_func.new_var("set_add")
            v.type = expr.resolved_type
            return v, expr.resolved_type

        if isinstance(obj_type, (HirDictType, HirSetType)) and method_name == 'remove':
            obj_var, _ = self._lower_expr(obj)
            v = self._current_func.new_var("remove")
            v.type = expr.resolved_type
            if isinstance(obj_type, HirDictType):
                key_var, _ = self._lower_expr(expr.args[0])
                opcode = Opcode.DICT_REMOVE
                meta = {
                    "key_type": obj_type.key,
                    "value_type": obj_type.value,
                    "key": key_var,
                    "value_callable_abi": getattr(obj_var, "dict_value_callable_abi", None),
                }
            else:
                key_var, _ = self._lower_expr_with_callable_abi_context(
                    expr.args[0],
                    expected_type=obj_type.inner,
                    allow_clean_callable=self._type_can_use_clean_callable_storage_context(obj_type.inner),
                )
                opcode = Opcode.SET_REMOVE
                meta = {
                    "elem_type": obj_type.inner,
                    "value": key_var,
                    **self._project_set_element_callable_metadata(obj_var),
                    "callable_storage_abi": getattr(obj_var, "callable_storage_abi", None),
                }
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
            mangled = function_owner_symbol_name(
                resolved_method,
                fallback_owner_name=owner_cls_name,
            )
        else:
            owner_cls_name = receiver_cls_name
            mangled = f"{receiver_cls_name}__{method_name}"
        unqualified_mangled = mangled
        if unqualified_mangled not in self._class_methods.get(owner_cls_name, set()):
            raise TypeError(f"unknown method {receiver_cls_name}.{method_name}")
        if resolved_method is not None:
            mangled = self._function_abi_symbol_name(
                resolved_method,
                fallback_owner_name=owner_cls_name,
            )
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
        self._emit_call_or_invoke(
            callee=MirOperand(kind='const', value=mangled),
            args=lowered_args,
            dest=v,
            return_type=expr.resolved_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(resolved_method),
        )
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
                    semantic_types_equal(
                        self._canonical_type(
                            getattr(left, "type_annotation", None)
                            or getattr(left, "resolved_type", None)
                        ),
                        self._canonical_type(
                            getattr(right, "type_annotation", None)
                            or getattr(right, "resolved_type", None)
                        ),
                    )
                    for left, right in zip(member_params, method_params)
                ):
                    return cls.name
        return None
