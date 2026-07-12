"""Function lowering 的 iterator_storage_analysis 职责分片 5。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirAttr,
    HirCall,
    HirClass,
    HirExpression,
    HirFor,
    HirFuncType,
    HirFunction,
    HirGenericClassTypeObjectExpr,
    HirNameRef,
    HirTupleType,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefExpr,
    HirVrefType,
)

class _FunctionLoweringIteratorStorageAnalysis05:
    """封装 iterator_storage_analysis 相关的 MIR lowering 行为。"""

    def _clean_callable_list_targets_from_dict_view_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        iterable_type = self._canonical_type(getattr(iterable, "resolved_type", None))
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.values.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.values.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not self._type_is_top_level_callable_list(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_dict_targets_from_dict_view_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        iterable_type = self._canonical_type(getattr(iterable, "resolved_type", None))
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.values.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.values.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.items.iterator"
            and len(stmt.targets) == 2
        ):
            target_index = 1
        elif (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.items.iterator"
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not self._type_is_top_level_callable_dict_value(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_tuple_targets_from_dict_items_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        iterable_type = self._canonical_type(getattr(iterable, "resolved_type", None))
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.items.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.items.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_dict_view_iterator_value(
                iterable.args[0],
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and len(stmt.targets) == 2
        ):
            source_type = self._canonical_type(getattr(iterable.args[0], "resolved_type", None))
            if self._is_dict_view_iterator_type(source_type) and source_type.name == "dict.items.iterator":
                target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = self._canonical_type(getattr(target_decls[target_index], "resolved_type", None))
        if not isinstance(target_type, HirTupleType):
            return set()
        if len(target_type.elements) < 2 or not isinstance(self._canonical_type(target_type.elements[1]), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _expr_uses_dynamic_exception_abi_call(
        self,
        expr: HirExpression,
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
        allow_clean_vref_dispatch: bool = False,
    ) -> bool:
        return (
            self._expr_uses_vref_dynamic_method_call(
                expr,
                allow_clean_dispatch=allow_clean_vref_dispatch,
            )
            or self._expr_uses_runtime_callable_call(
                expr,
                current_func=current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
        )

    def _expr_uses_vref_dynamic_method_call(
        self,
        expr: HirExpression,
        *,
        allow_clean_dispatch: bool = False,
    ) -> bool:
        for node in self._walk_expressions(expr):
            if not isinstance(node, HirCall):
                continue
            callee = getattr(node, "callee", None)
            if not isinstance(callee, HirAttr):
                continue
            receiver_expr = self._effective_vref_receiver_expr(callee.obj)
            if receiver_expr is callee.obj and isinstance(callee.obj, HirGenericClassTypeObjectExpr):
                continue
            receiver_type = self._canonical_type(getattr(receiver_expr, "resolved_type", None))
            if isinstance(receiver_type, HirVrefType):
                if allow_clean_dispatch and self._vref_dynamic_call_can_use_clean_abi(node):
                    continue
                return True
        return False

    def _vref_dynamic_call_can_use_clean_abi(self, call: HirCall) -> bool:
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirAttr):
            return False
        interface_method = getattr(call, "resolved_func", None)
        if not isinstance(interface_method, HirFunction):
            return False
        receiver_expr = self._effective_vref_receiver_expr(callee.obj)
        if receiver_expr is callee.obj and isinstance(callee.obj, HirGenericClassTypeObjectExpr):
            return False
        receiver_type = self._canonical_type(getattr(receiver_expr, "resolved_type", None))
        if isinstance(receiver_type, HirVrefType):
            if self._vref_receiver_is_type_object_owned_result_view(receiver_expr):
                return True
            if self._vref_receiver_expr_can_use_clean_abi(receiver_expr):
                return True
        if not isinstance(callee.obj, HirVrefExpr):
            return False
        if (
            self._expr_creates_cleanup_temporary(callee.obj.target)
            and not self._vref_expr_cleanup_temporary_can_use_clean_abi(callee.obj.target)
        ):
            return False
        actual_cls = self._vref_expr_actual_class(callee.obj)
        if actual_cls is None:
            return False
        actual_method = self._vref_runtime_class_actual_method(actual_cls, interface_method)
        if isinstance(actual_method, HirFunction):
            return True
        # The vtable builder emits clean unimplemented stubs for soft interface
        # mismatches/default misses, so callers can still use the clean slot.
        return True

    def _vref_dynamic_call_actual_methods(self, call: HirCall) -> list[HirFunction]:
        if not self._vref_dynamic_call_can_use_clean_abi(call):
            return []
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirAttr):
            return []
        interface_method = getattr(call, "resolved_func", None)
        if not isinstance(interface_method, HirFunction):
            return []
        receiver_expr = self._effective_vref_receiver_expr(callee.obj)
        if isinstance(callee.obj, HirVrefExpr):
            actual_cls = self._vref_expr_actual_class(callee.obj)
            actual = self._vref_runtime_class_actual_method(actual_cls, interface_method) if actual_cls is not None else None
            return [actual] if isinstance(actual, HirFunction) else []
        receiver_type = self._canonical_type(getattr(receiver_expr, "resolved_type", None))
        if not isinstance(receiver_type, HirVrefType):
            return []
        target_type = self._canonical_type(receiver_type.inner)
        if not isinstance(target_type, HirUnresolvedType):
            return []
        target_cls = self._vref_class_for_target_name(target_type.name)
        if target_cls is None:
            return []
        actuals: list[HirFunction] = []
        for cls in self._vref_runtime_classes_for_target(target_cls.name):
            actual = self._vref_runtime_class_actual_method(cls, interface_method)
            if isinstance(actual, HirFunction):
                actuals.append(actual)
        return actuals

    def _vref_expr_cleanup_temporary_can_use_clean_abi(self, expr: HirExpression) -> bool:
        if self._vref_expr_class_value_call_cleanup_temporary_can_use_clean_abi(expr):
            return True
        if self._expr_may_unwind_before_assignment_completes(expr, set()):
            return False
        return True

    def _vref_expr_class_value_call_cleanup_temporary_can_use_clean_abi(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirCall):
            return False
        callee = getattr(expr, "callee", None)
        if not isinstance(callee, HirNameRef):
            return False
        target = getattr(callee, "resolved_def", None)
        if isinstance(target, HirVarDecl):
            target = getattr(target, "_class_alias", None)
        if not isinstance(target, HirClass):
            return False
        if getattr(expr, "kw_unpack_args", None) or getattr(expr, "kwargs", None):
            return False
        if not self._class_value_storage_supports_zero_cost_fast_path(target):
            return False
        if self._new_receiver_class_value_requires_cleanup(getattr(expr, "resolved_type", None)):
            return False
        for arg in list(getattr(expr, "args", []) or []):
            if self._expr_creates_cleanup_temporary(arg):
                return False
            if self._expr_may_unwind_before_assignment_completes(arg, set()):
                return False
        targets = self._call_target_functions(expr)
        return all(self._function_supports_zero_cost_fast_path(resolved) for resolved in targets)
