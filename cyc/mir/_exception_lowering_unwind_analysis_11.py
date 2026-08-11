"""Exception lowering 的 unwind_analysis 职责分片 11。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    BUILTIN_EXCEPTIONS,
    HirCall,
    HirFunction,
    HirNameRef,
    HirRaise,
    exception_matches,
)

class _ExceptionLoweringUnwindAnalysis11:
    """封装 unwind_analysis 相关的 zero-cost EH 行为。"""

    def _raise_expr_unwind_exception_names(
        self,
        stmt: HirRaise,
        visiting: set[int],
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
    ) -> set[str] | None:
        expr = stmt.expr
        if not isinstance(expr, HirCall):
            return set()
        names: set[str] = set()
        arg_exprs = list(expr.args)
        arg_exprs.extend((expr.kwargs or {}).values())
        for arg in arg_exprs:
            arg_names = self._expr_call_unwind_exception_names(
                arg,
                visiting,
                current_func=current_func,
                allow_clean_callable_calls=True,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
            if arg_names is None:
                return None
            names.update(arg_names)
        ctor = getattr(expr, "resolved_ctor", None)
        if isinstance(ctor, HirFunction):
            ctor_names = self._call_target_body_unwind_exception_names_in_zero_cost_context(
                ctor,
                visiting,
                call=expr,
                current_func=current_func,
            )
            if ctor_names is None:
                return None
            names.update(ctor_names)
        return names

    def _expr_call_unwind_exception_names(
        self,
        expr,
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
        allow_clean_callable_calls: bool = False,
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
    ) -> set[str] | None:
        names: set[str] = set()
        for node in self._walk_expressions(expr):
            metadata_names = self._metadata_expr_unwind_exception_names(
                node,
                visiting,
                current_func=current_func,
            )
            if metadata_names is None:
                return None
            names.update(metadata_names)
            if not isinstance(node, HirCall):
                continue
            if self._call_is_known_no_unwind_builtin_name(node):
                continue
            if self._call_is_known_no_unwind_runtime_method(node):
                continue
            if self._call_is_known_no_unwind_ref_deref(node):
                continue
            if self._call_is_known_no_unwind_clean_callable_iter(
                node,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            ):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                if not allow_clean_callable_calls:
                    return None
                thrown_names = self._call_unwind_exception_names_in_zero_cost_context(
                    node,
                    visiting,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                )
                if thrown_names is None:
                    return None
                names.update(thrown_names)
                continue
            for target in targets:
                thrown_names = self._call_target_unwind_exception_names_in_zero_cost_context(
                    target,
                    visiting,
                    call=node,
                    current_func=current_func,
                )
                if thrown_names is None:
                    return None
                names.update(thrown_names)
        return names

    def _raise_is_caught_by_except_clauses(self, stmt: HirRaise, except_clauses) -> bool:
        exact_name = self._zero_cost_raise_exact_exception_name(stmt)
        if exact_name is None:
            return False
        return self._exception_type_name_matches_any_catch(exact_name, except_clauses)

    def _exception_type_name_matches_any_catch(self, exact_name: str, except_clauses) -> bool:
        return any(self._exception_type_name_matches_catch(exact_name, caught_name) for caught_name, _, _ in except_clauses)

    def _zero_cost_raise_exact_exception_name(self, stmt: HirRaise) -> str | None:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return expr.callee.name
        return None

    def _exception_type_name_matches_catch(self, exact_name: str, caught_name: str | None) -> bool:
        if caught_name == "BaseException":
            return True
        if caught_name is None:
            return False
        if exact_name in BUILTIN_EXCEPTIONS:
            return exception_matches(exact_name, caught_name)
        if exact_name in getattr(self, "_class_fields", {}):
            return self._exception_class_matches(exact_name, caught_name)
        return False

    def _expr_calls_only_zero_cost_functions(self, expr) -> bool:
        for node in self._walk_expressions(expr):
            if not isinstance(node, HirCall):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                return False
            for resolved in targets:
                if self._function_is_unsupported_exception_abi_boundary(resolved):
                    return False
        return True

    def _zero_cost_user_exception_raise_parts(
        self,
        stmt: HirRaise,
    ) -> tuple[str, HirFunction | None, HirCall]:
        expr = stmt.expr
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            class_name = expr.callee.name
            ctor = expr.resolved_ctor
            if ctor is not None and not isinstance(ctor, HirFunction):
                raise TypeError("resolved exception constructor must be a function")
            return class_name, ctor, expr
        if isinstance(expr, HirNameRef):
            class_name = expr.name
            ctor = expr.resolved_exception_constructor
            if ctor is not None and not isinstance(ctor, HirFunction):
                raise TypeError("resolved exception constructor must be a function")
            return class_name, ctor, HirCall(callee=HirNameRef(name=class_name), args=[], kwargs={})
        raise NotImplementedError("zero-cost user exception raise requires class constructor call or class name")
