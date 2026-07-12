"""Exception lowering 的 finally_fast_path 职责分片 9。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAttr,
    HirCall,
    HirFuncType,
    HirFunction,
    HirRaise,
)

class _ExceptionLoweringFinallyFastPath09:
    """封装 finally_fast_path 相关的 zero-cost EH 行为。"""

    def _stmt_calls_only_zero_cost_direct_functions(self, stmt) -> bool:
        saw_call = False
        metadata_targets = self._metadata_stmt_target_functions(stmt)
        if metadata_targets:
            saw_call = True
            if not self._metadata_targets_are_zero_cost(metadata_targets):
                return False
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                metadata_targets = self._metadata_expr_target_functions(node)
                if metadata_targets:
                    saw_call = True
                    if not self._metadata_targets_are_zero_cost(metadata_targets):
                        return False
                if not isinstance(node, HirCall):
                    continue
                saw_call = True
                if self._call_is_known_no_unwind_builtin_name(node):
                    continue
                if self._call_is_known_no_unwind_runtime_method(node):
                    continue
                if self._call_is_known_no_unwind_ref_deref(node):
                    continue
                if self._call_is_known_no_unwind_default_class_construction(node):
                    continue
                if self._expr_uses_dynamic_exception_abi_call(node):
                    return False
                targets = self._call_target_functions(node)
                if not targets:
                    return False
                for resolved in targets:
                    if self._function_is_unsupported_exception_abi_boundary(resolved):
                        return False
        return saw_call

    def _stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
        self,
        stmt,
        *,
        current_func: HirFunction | None,
        clean_callable_names: set[str] | None,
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
    ) -> bool:
        saw_call = False
        if self._stmt_calls_explicit_exception_abi_function(
            stmt,
            current_func,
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
        ):
            return False
        metadata_targets = self._metadata_stmt_target_functions(stmt)
        if metadata_targets:
            saw_call = True
            if not self._metadata_targets_are_zero_cost_or_bridgeable(metadata_targets):
                return False
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                metadata_targets = self._metadata_expr_target_functions(node)
                if metadata_targets:
                    saw_call = True
                    if not self._metadata_targets_are_zero_cost_or_bridgeable(metadata_targets):
                        return False
                if not isinstance(node, HirCall):
                    continue
                saw_call = True
                if self._call_is_known_no_unwind_builtin_name(node):
                    continue
                if self._call_is_known_no_unwind_runtime_method(node):
                    continue
                if self._call_is_known_no_unwind_ref_deref(node):
                    continue
                if self._call_is_known_no_unwind_default_class_construction(node):
                    continue
                if self._expr_uses_vref_dynamic_method_call(node, allow_clean_dispatch=True):
                    return False
                callee = getattr(node, "callee", None)
                if isinstance(callee, HirAttr) and self._vref_dynamic_call_can_use_clean_abi(node):
                    continue
                targets = self._call_target_functions(node)
                if targets:
                    all_supported = True
                    for resolved in targets:
                        if self._call_target_uses_unbridgeable_explicit_exception_abi(node, resolved):
                            all_supported = False
                            break
                    if all_supported:
                        continue
                    return False
                else:
                    callee_type = self._canonical_type(getattr(callee, "resolved_type", None))
                    if isinstance(callee_type, HirFuncType):
                        if self._expr_is_clean_callable_value_or_storage_element(
                            callee,
                            clean_callable_names=clean_callable_names,
                            clean_callable_list_names=clean_callable_list_names,
                            clean_callable_dict_names=clean_callable_dict_names,
                            clean_callable_tuple_names=clean_callable_tuple_names,
                            clean_callable_array_names=clean_callable_array_names,
                        ):
                            continue
                        if self._expr_is_top_level_legacy_callable_boundary_value(callee, legacy_callable_boundary_names):
                            continue
                        if self._expr_is_legacy_callable_storage_element(callee):
                            continue
                    return False
        return saw_call

    def _stmt_calls_only_zero_cost_no_unwind_functions(self, stmt, visiting: set[int] | None = None) -> bool:
        saw_call = False
        if visiting is None:
            visiting = set()
        metadata_targets = self._metadata_stmt_target_functions(stmt)
        if metadata_targets:
            saw_call = True
            if not self._metadata_targets_are_zero_cost_no_unwind(metadata_targets, visiting):
                return False
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                metadata_targets = self._metadata_expr_target_functions(node)
                if metadata_targets:
                    saw_call = True
                    if not self._metadata_targets_are_zero_cost_no_unwind(metadata_targets, visiting):
                        return False
                if not isinstance(node, HirCall):
                    continue
                saw_call = True
                if self._call_is_known_no_unwind_builtin_name(node):
                    continue
                if self._call_is_known_no_unwind_runtime_method(node):
                    continue
                if self._call_is_known_no_unwind_ref_deref(node):
                    continue
                if self._call_is_known_no_unwind_default_class_construction(node):
                    continue
                if self._expr_uses_dynamic_exception_abi_call(node):
                    return False
                targets = self._call_target_functions(node)
                if not targets:
                    return False
                for resolved in targets:
                    if self._function_is_unsupported_exception_abi_boundary(resolved):
                        return False
                    if self._function_exception_effect_summary(
                        resolved,
                        visiting,
                    ).may_unwind:
                        return False
        return saw_call

    def _metadata_targets_are_zero_cost(self, targets: list[HirFunction]) -> bool:
        return all(
            not self._function_is_unsupported_exception_abi_boundary(target)
            for target in targets
        )

    def _metadata_targets_are_zero_cost_or_bridgeable(self, targets: list[HirFunction]) -> bool:
        for target in targets:
            if self._static_function_uses_unbridgeable_explicit_exception_abi(target):
                return False
        return True

    def _metadata_targets_are_zero_cost_no_unwind(
        self,
        targets: list[HirFunction],
        visiting: set[int],
    ) -> bool:
        for target in targets:
            if self._function_is_unsupported_exception_abi_boundary(target):
                return False
            if self._function_exception_effect_summary(
                target,
                visiting,
            ).may_unwind:
                return False
        return True

    def _finally_body_needs_active_eh_region_after_pending_exception(self, body) -> bool:
        if any(isinstance(nested, HirRaise) for nested in self._walk_statements(body)):
            return True
        if self._finally_body_contains_call(body):
            return not self._finally_body_calls_only_zero_cost_no_unwind_functions(body)
        current_func = getattr(self, "_current_func", None)
        if not isinstance(current_func, HirFunction):
            return True
        return self._body_exception_effect_summary(
            body,
            current_func,
            set(),
        ).may_unwind

    def _stmt_contains_call_expr(self, stmt) -> bool:
        if self._metadata_stmt_target_functions(stmt):
            return True
        return any(
            isinstance(node, HirCall) or bool(self._metadata_expr_target_functions(node))
            for expr in self._stmt_expressions(stmt)
            for node in self._walk_expressions(expr)
        )
