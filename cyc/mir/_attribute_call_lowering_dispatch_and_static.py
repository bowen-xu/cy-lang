"""Attribute call lowering 的 dispatch_and_static 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.call_attr import (
    HirCall,
    HirClass,
    HirModule,
    HirNameRef,
    HirVarDecl,
    HirVrefType,
    MirOperand,
)


class _AttributeCallLoweringDispatchAndStatic:
    """封装属性调用的 dispatch_and_static 阶段。"""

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
        self._emit_call_or_invoke(
            callee=MirOperand(kind='const', value=callee_name),
            args=lowered_args,
            dest=v,
            return_type=expr.resolved_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(expr.resolved_func),
        )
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
        self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=v,
            return_type=expr.resolved_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(resolved_method),
        )
        return v, expr.resolved_type
