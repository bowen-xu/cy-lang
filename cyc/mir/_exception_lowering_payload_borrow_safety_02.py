"""Exception lowering 的 payload_borrow_safety 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirArrayType,
    HirAttr,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictType,
    HirFunction,
    HirIListType,
    HirListType,
    HirNameRef,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirSetType,
    HirTupleType,
    decorators_mark_const_method,
)

class _ExceptionLoweringPayloadBorrowSafety02:
    """封装 payload_borrow_safety 相关的 zero-cost EH 行为。"""

    def _payload_ref_method_receiver(self, call: HirCall):
        callee = call.callee
        if not isinstance(callee, HirAttr):
            return None
        receiver = getattr(call, "_cref_method_receiver", None) or callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            return receiver.source
        return receiver

    def _payload_ref_method_receiver_is_safe_read_only(
        self,
        call: HirCall,
        caught_name: str,
        *,
        visiting: set[tuple[int, str, str]],
    ) -> bool:
        if self._payload_ref_method_receiver(call) is None:
            return False
        targets = self._call_target_functions(call)
        if not targets:
            return False
        for target in targets:
            if getattr(target, "_owner_class_name", None) != caught_name:
                return False
            if not decorators_mark_const_method(getattr(target, "decorator_calls", [])):
                return False
            params = list(getattr(target, "params", []) or [])
            if not params or params[0].name != "self":
                return False
            if not self._function_uses_user_exception_payload_ref_param_read_only(
                target,
                params[0].name,
                caught_name,
                visiting=visiting,
                require_param_ref_type=False,
                allow_direct_borrowed_return=True,
                allow_direct_borrowed_container_return=True,
            ):
                return False
        return True

    def _payload_ref_call_arg_is_safe_builtin_container_len(
        self,
        call: HirCall,
        arg,
        caught_name: str,
    ) -> bool:
        if not isinstance(call.callee, HirNameRef) or call.callee.name != "len":
            return False
        if call.kwargs or getattr(call, "kw_unpack_args", None):
            return False
        raw_args = list(getattr(call, "args", []) or [])
        if len(raw_args) != 1 or raw_args[0] is not arg:
            return False
        typ = self._canonical_type(getattr(arg, "resolved_type", None))
        if not isinstance(typ, (HirListType, HirIListType, HirDictType, HirTupleType, HirSetType, HirArrayType)):
            return False
        return self._type_contains_ref_to_user_exception_class(typ, caught_name)

    def _payload_ref_call_param_for_arg(self, call: HirCall, target: HirFunction, arg):
        raw_args = list(getattr(call, "args", []) or [])
        kwargs = getattr(call, "kwargs", None) or {}
        if getattr(call, "kw_unpack_args", None):
            return None
        params = [
            param for param in getattr(target, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        skip_self = bool(params) and params[0].name == "self" and len(params) == len(raw_args) + 1
        complete_call_args = getattr(self, "_complete_call_args", None)
        completed_args = (
            complete_call_args(target, raw_args, kwargs, skip_self=skip_self)
            if complete_call_args is not None
            else raw_args
        )
        if arg in raw_args:
            raw_index = raw_args.index(arg)
            param_index = raw_index + (1 if skip_self else 0)
            if param_index < len(params):
                return params[param_index]
        if arg in kwargs.values():
            for name, value in kwargs.items():
                if value is not arg:
                    continue
                return next((param for param in params if param.name == name), None)
        if arg in completed_args:
            index = completed_args.index(arg)
            if skip_self:
                index += 1
            if index < len(params):
                return params[index]
        return None

    def _function_uses_user_exception_payload_ref_param_read_only(
        self,
        func: HirFunction,
        param_name: str,
        caught_name: str,
        *,
        visiting: set[tuple[int, str, str]],
        require_param_ref_type: bool = True,
        allow_direct_borrowed_return: bool = False,
        allow_direct_borrowed_container_return: bool = False,
    ) -> bool:
        key = (id(func), param_name, caught_name)
        if key in visiting:
            return False
        param = next((param for param in getattr(func, "params", []) if param.name == param_name), None)
        if param is None:
            return False
        if require_param_ref_type:
            if not self._type_contains_ref_to_user_exception_class(
                getattr(param, "type_annotation", None) or getattr(param, "resolved_type", None),
                caught_name,
            ):
                return False
        body = list(getattr(func, "body", []) or [])
        visiting.add(key)
        try:
            for nested in self._walk_statements(body):
                ref_alias_names, container_alias_names = self._payload_ref_escape_alias_info(
                    body,
                    {param_name},
                    caught_name,
                    until_stmt=nested,
                    visiting=visiting,
                )
                if self._stmt_uses_user_exception_payload_ref_mutably(
                    nested,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                    visiting=visiting,
                ):
                    return False
                if self._stmt_stores_user_exception_payload_ref_to_persistent_storage(
                    nested,
                    caught_name,
                    param_name,
                    body=body,
                ):
                    return False
                if self._stmt_passes_user_exception_payload_ref_to_call(
                    nested,
                    caught_name,
                    param_name,
                    body=body,
                    visiting=visiting,
                ):
                    return False
                if isinstance(nested, HirReturn):
                    returns_payload_ref = self._return_escapes_user_exception_payload_ref(
                        nested,
                        caught_name,
                        param_name,
                        body=body,
                    )
                    direct_borrowed_ref_return = (
                        allow_direct_borrowed_return
                        and self._expr_is_direct_borrowed_payload_ref_return(
                            nested.value,
                            ref_alias_names,
                            container_alias_names,
                            caught_name,
                            visiting=visiting,
                        )
                    )
                    direct_borrowed_container_return = (
                        allow_direct_borrowed_container_return
                        and self._expr_is_direct_borrowed_payload_ref_container_return(
                            nested.value,
                            ref_alias_names,
                            container_alias_names,
                            caught_name,
                            visiting=visiting,
                        )
                    )
                    if (
                        returns_payload_ref
                        and not direct_borrowed_ref_return
                        and not direct_borrowed_container_return
                    ):
                        return False
                if isinstance(nested, HirRaise):
                    if self._expr_yields_payload_ref_alias(
                        nested.expr,
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    ):
                        return False
            return True
        finally:
            visiting.remove(key)

    def _expr_is_direct_borrowed_payload_ref_return(
        self,
        expr,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str,
        *,
        visiting: set[tuple[int, str, str]],
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in ref_alias_names
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            return self._expr_references_names(expr.target, ref_alias_names)
        if not isinstance(expr, HirCall):
            return False
        if not self._type_contains_ref_to_user_exception_class(
            getattr(expr, "resolved_type", None),
            caught_name,
        ):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        raw_args = list(getattr(expr, "args", []) or [])
        kwargs = getattr(expr, "kwargs", None) or {}
        if getattr(expr, "kw_unpack_args", None):
            return False
        receiver = self._payload_ref_method_receiver(expr)
        receiver_is_payload_ref = receiver is not None and (
            self._expr_is_payload_ref_alias(receiver, ref_alias_names)
            or self._expr_yields_payload_ref_alias(
                receiver,
                ref_alias_names,
                container_alias_names,
                caught_name,
            )
        )
        if receiver_is_payload_ref:
            for target in targets:
                if getattr(target, "_owner_class_name", None) != caught_name:
                    return False
                if not decorators_mark_const_method(getattr(target, "decorator_calls", [])):
                    return False
                params = list(getattr(target, "params", []) or [])
                if not params or params[0].name != "self":
                    return False
                if not self._function_uses_user_exception_payload_ref_param_read_only(
                    target,
                    params[0].name,
                    caught_name,
                    visiting=visiting,
                    require_param_ref_type=False,
                    allow_direct_borrowed_return=True,
                    allow_direct_borrowed_container_return=True,
                ):
                    return False
            return True
        candidate_args = [
            arg for arg in [*raw_args, *kwargs.values()]
            if self._expr_yields_payload_ref_alias(
                arg,
                ref_alias_names,
                container_alias_names,
                caught_name,
            )
            and not self._expr_yields_payload_ref_container_alias(
                arg,
                container_alias_names,
            )
        ]
        if not candidate_args:
            return False
        for target in targets:
            target_param = None
            for arg in candidate_args:
                param = self._payload_ref_call_param_for_arg(expr, target, arg)
                if param is not None:
                    target_param = param
                    break
            if target_param is None:
                return False
            if not self._function_uses_user_exception_payload_ref_param_read_only(
                target,
                target_param.name,
                caught_name,
                visiting=visiting,
                allow_direct_borrowed_return=True,
            ):
                return False
        return True
