"""Attribute call lowering 的 arguments_and_receiver 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.call_attr import (
    HirExpression,
    HirFunction,
    HirUnresolvedType,
    MirInstr,
    MirOperand,
    Opcode,
    class_base_field_offset,
    decorators_mark_staticmethod,
)


class _AttributeCallLoweringArgumentsAndReceiver:
    """封装属性调用的 arguments_and_receiver 阶段。"""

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
                    params[param_index].type_annotation or getattr(params[param_index], "resolved_type", None)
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
        return self._current_function_uses_zero_cost_call_cleanup()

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
        self._mark_callable_result_storage_abi_from_function(
            result,
            result_type,
            resolved_func,
        )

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
