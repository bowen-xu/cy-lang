"""Exception lowering 的 unwind_analysis 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirCrefType,
    HirDictType,
    HirFor,
    HirFunction,
    HirListType,
    HirNameRef,
    HirRaise,
    HirRefType,
    HirSetType,
    HirSubscript,
    HirTry,
    HirTupleType,
    HirWhile,
)

class _ExceptionLoweringUnwindAnalysis02:
    """封装 unwind_analysis 相关的 zero-cost EH 行为。"""

    def _metadata_expr_may_unwind_in_zero_cost_context(self, expr, visiting: set[int]) -> bool:
        return any(
            self._function_may_unwind_in_zero_cost_context(target, visiting)
            for target in self._metadata_expr_target_functions(expr)
        )

    def _metadata_stmt_may_unwind_in_zero_cost_context(self, stmt, visiting: set[int]) -> bool:
        return any(
            self._function_may_unwind_in_zero_cost_context(target, visiting)
            for target in self._metadata_stmt_target_functions(stmt)
        )

    def _metadata_expr_target_functions(self, expr) -> list[HirFunction]:
        targets: list[HirFunction] = []
        if isinstance(expr, HirBinOp):
            resolved = getattr(expr, "resolved_func", None)
            if isinstance(resolved, HirFunction):
                targets.append(resolved)
            for attr in ("_sequence_len_func", "_sequence_getitem_func"):
                func = getattr(expr, attr, None)
                if isinstance(func, HirFunction):
                    targets.append(func)
        elif isinstance(expr, HirSubscript):
            resolved = getattr(expr, "resolved_func", None)
            if isinstance(resolved, HirFunction):
                targets.append(resolved)
        return self._unique_metadata_targets(targets)

    def _metadata_stmt_target_functions(self, stmt) -> list[HirFunction]:
        targets: list[HirFunction] = []
        if isinstance(stmt, HirAssign):
            assign_func = getattr(stmt, "_assign_func", None)
            if isinstance(assign_func, HirFunction):
                targets.append(assign_func)
            target_walker = getattr(self, "_assignment_targets_with_resolved_setitem", None)
            if target_walker is not None:
                for target in target_walker(getattr(stmt, "target", None)):
                    setitem = getattr(target, "resolved_setitem", None)
                    if isinstance(setitem, HirFunction):
                        targets.append(setitem)
        elif isinstance(stmt, HirFor):
            for attr in ("_iterator_iter_func", "_sequence_len_func", "_sequence_getitem_func"):
                func = getattr(stmt, attr, None)
                if isinstance(func, HirFunction):
                    targets.append(func)
        return self._unique_metadata_targets(targets)

    def _unique_metadata_targets(self, targets: list[HirFunction]) -> list[HirFunction]:
        seen: set[int] = set()
        unique: list[HirFunction] = []
        for target in targets:
            target_id = id(target)
            if target_id in seen:
                continue
            seen.add(target_id)
            unique.append(target)
        return unique

    def _call_is_known_no_unwind_runtime_method(self, call: HirCall) -> bool:
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirAttr):
            return False
        receiver_type = self._canonical_type(getattr(callee.obj, "resolved_type", None))
        if isinstance(receiver_type, HirListType) and callee.name == "append":
            return True
        if isinstance(receiver_type, HirSetType) and callee.name in {"add", "remove"}:
            return True
        if isinstance(receiver_type, HirDictType) and callee.name == "remove":
            return True
        if isinstance(receiver_type, HirDictType) and callee.name in {"values", "items"}:
            return True
        return False

    def _call_is_known_no_unwind_builtin_name(self, call: HirCall) -> bool:
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirNameRef):
            return False
        if callee.name == "len" and getattr(call, "resolved_func", None) is None:
            return True
        if callee.name in {"iter", "enumerate"} and len(getattr(call, "args", []) or []) == 1 and not call.kwargs:
            source_type = self._canonical_type(getattr(call.args[0], "resolved_type", None))
            return isinstance(source_type, (HirListType, HirTupleType))
        return False

    def _call_is_known_no_unwind_ref_deref(self, call: HirCall) -> bool:
        if getattr(call, "args", None) or getattr(call, "kwargs", None) or getattr(call, "kw_unpack_args", None):
            return False
        canonical_type = getattr(self, "_canonical_type", lambda typ: typ)
        callee_type = canonical_type(getattr(call.callee, "resolved_type", None))
        return isinstance(callee_type, (HirRefType, HirCrefType))

    def _call_is_known_no_unwind_default_class_construction(self, call: HirCall) -> bool:
        if getattr(call, "args", None) or getattr(call, "kwargs", None) or getattr(call, "kw_unpack_args", None):
            return False
        if not hasattr(self, "_constructor_class_for_call"):
            return False
        cls = self._constructor_class_for_call(call)
        if not isinstance(cls, HirClass):
            return False
        if self._resolved_constructor_for_call(call) is not None:
            return False
        return self._class_value_storage_supports_zero_cost_fast_path(cls)

    def _call_is_known_no_unwind_clean_callable_iter(
        self,
        call: HirCall,
        *,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        callee = getattr(call, "callee", None)
        if not (
            isinstance(callee, HirNameRef)
            and callee.name in {"iter", "enumerate"}
            and len(call.args) == 1
            and not call.kwargs
        ):
            return False
        source = call.args[0]
        if isinstance(source, HirNameRef):
            if callee.name == "enumerate":
                return (
                    source.name in (clean_callable_list_names or set())
                    or source.name in (clean_callable_set_names or set())
                    or source.name in (clean_callable_list_iterator_names or set())
                    or source.name in (clean_callable_set_iterator_names or set())
                    or source.name in (clean_callable_tuple_names or set())
                    or source.name in (clean_callable_tuple_iterator_names or set())
                    or source.name in (clean_callable_dict_view_iterator_names or set())
                )
            return (
                source.name in (clean_callable_list_names or set())
                or source.name in (clean_callable_set_names or set())
                or source.name in (clean_callable_list_iterator_names or set())
                or source.name in (clean_callable_set_iterator_names or set())
                or source.name in (clean_callable_tuple_names or set())
                or source.name in (clean_callable_tuple_iterator_names or set())
                or source.name in (clean_callable_dict_view_iterator_names or set())
            )
        if self._expr_is_clean_callable_list_value(
            source,
            clean_list_names=clean_callable_list_names,
            clean_tuple_names=clean_callable_tuple_names,
        ):
            return True
        if self._expr_is_clean_callable_tuple_value(
            source,
            clean_tuple_names=clean_callable_tuple_names,
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
        ):
            return True
        if self._expr_is_clean_callable_set_value(
            source,
            clean_set_names=clean_callable_set_names,
        ):
            return True
        if self._expr_is_clean_callable_list_iterator_value(
            source,
            clean_callable_list_names,
            clean_callable_list_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_set_iterator_value(
            source,
            clean_callable_set_names,
            clean_callable_set_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_tuple_iterator_value(
            source,
            clean_callable_tuple_names,
            clean_callable_tuple_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_dict_view_iterator_value(
            source,
            clean_callable_dict_names,
            clean_callable_dict_view_iterator_names,
        ):
            return True
        return (
            isinstance(source, HirCall)
            and isinstance(source.callee, HirAttr)
            and source.callee.name in {"values", "items"}
            and not source.args
            and not source.kwargs
            and self._expr_is_clean_callable_dict_value(
                source.callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
        )

    def _try_finally_supports_zero_cost_no_unwind_control_flow(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        if not (
            self._try_finally_supports_zero_cost_return_cleanup(
                stmt,
                current_func=current_func,
                visiting=visiting,
            )
            or self._try_finally_supports_zero_cost_loop_exit_cleanup(
                stmt,
                current_func=current_func,
                visiting=visiting,
            )
        ):
            return False
        for nested in self._walk_statements_skipping_supported_nested_try(
            [*stmt.body, *stmt.finally_body],
            current_func=current_func,
            visiting=visiting,
        ):
            if nested is stmt:
                continue
            if isinstance(nested, HirRaise):
                return False
            if isinstance(nested, HirTry):
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                    nested,
                    current_func,
                    visiting,
                ):
                    continue
                if not self._try_finally_supports_zero_cost_normal_only(
                    nested,
                    current_func=current_func,
                    visiting=visiting,
                ):
                    return False
                continue
            if isinstance(nested, (HirFor, HirWhile, HirFunction)):
                return False
            if self._stmt_uses_dynamic_exception_abi_call(nested, allow_clean_vref_dispatch=True):
                return False
            if self._stmt_calls_explicit_exception_abi_function(nested, current_func):
                return False
            for expr in self._stmt_expressions(nested):
                for node in self._walk_expressions(expr):
                    if not isinstance(node, HirCall):
                        continue
                    targets = self._call_target_functions(node)
                    if not targets:
                        return False
                    for target in targets:
                        if self._function_may_unwind_in_zero_cost_context(target, visiting):
                            return False
        return True
