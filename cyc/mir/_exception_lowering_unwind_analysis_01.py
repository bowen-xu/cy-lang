"""Exception lowering 的 unwind_analysis 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirCall,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirRaise,
    HirTry,
    HirWhile,
    _TryCallableContext,
)

class _ExceptionLoweringUnwindAnalysis01:
    """封装 unwind_analysis 相关的 zero-cost EH 行为。"""

    def _function_may_unwind_in_zero_cost_context(self, func: HirFunction, visiting: set[int] | None = None) -> bool:
        return self._function_exception_effect_summary(func, visiting).may_unwind

    def _legacy_function_may_unwind_in_zero_cost_context(
        self,
        func: HirFunction,
        visiting: set[int] | None = None,
    ) -> bool:
        if visiting is None:
            visiting = set()
        if id(func) in visiting:
            return False
        visiting.add(id(func))
        try:
            if self._function_is_unsupported_exception_abi_boundary(func):
                return True
            return self._body_may_unwind_in_zero_cost_context(getattr(func, "body", []), func, visiting)
        finally:
            visiting.remove(id(func))

    def _body_may_unwind_in_zero_cost_context(
        self,
        body,
        current_func: HirFunction,
        visiting: set[int],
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
    ) -> bool:
        clean_context = self._normalized_clean_callable_context(
            current_func,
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
        context = _TryCallableContext.from_normalized_context(
            clean_context,
            clean_context["legacy_callable_boundary_names"],
        )
        clean_callable_names = context.clean_callable_names
        clean_callable_list_names = context.clean_callable_list_names
        clean_callable_dict_names = context.clean_callable_dict_names
        clean_callable_set_names = context.clean_callable_set_names
        clean_callable_tuple_names = context.clean_callable_tuple_names
        clean_callable_array_names = context.clean_callable_array_names
        clean_callable_list_iterator_names = context.clean_callable_list_iterator_names
        clean_callable_set_iterator_names = context.clean_callable_set_iterator_names
        clean_callable_tuple_iterator_names = context.clean_callable_tuple_iterator_names
        clean_callable_array_iterator_names = context.clean_callable_array_iterator_names
        clean_callable_dict_view_iterator_names = context.clean_callable_dict_view_iterator_names
        legacy_callable_boundary_names = context.legacy_callable_boundary_names
        for stmt in body:
            if self._stmt_may_unwind_in_zero_cost_context(
                stmt,
                current_func,
                visiting,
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
            ):
                return True
            self._update_clean_callable_context_from_stmt(
                stmt,
                clean_callable_names,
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
            )
            self._update_legacy_callable_boundary_context_from_stmt(stmt, legacy_callable_boundary_names)
        return False

    def _stmt_may_unwind_in_zero_cost_context(
        self,
        stmt,
        current_func: HirFunction,
        visiting: set[int],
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
    ) -> bool:
        if isinstance(stmt, HirRaise):
            return True
        if isinstance(stmt, HirTry):
            if self._try_finally_supports_zero_cost_normal_only(stmt, current_func=current_func, visiting=visiting):
                return False
            if self._try_finally_supports_zero_cost_no_unwind_control_flow(stmt, current_func, visiting):
                return False
            return self._try_except_may_unwind_in_zero_cost_context(stmt, current_func, visiting)
        clean_context = self._normalized_clean_callable_context(
            current_func,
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
        clean_callable_names = clean_context["clean_callable_names"]
        clean_callable_list_names = clean_context["clean_callable_list_names"]
        clean_callable_dict_names = clean_context["clean_callable_dict_names"]
        clean_callable_set_names = clean_context["clean_callable_set_names"]
        clean_callable_tuple_names = clean_context["clean_callable_tuple_names"]
        clean_callable_array_names = clean_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = clean_context["clean_callable_list_iterator_names"]
        clean_callable_set_iterator_names = clean_context["clean_callable_set_iterator_names"]
        clean_callable_tuple_iterator_names = clean_context["clean_callable_tuple_iterator_names"]
        clean_callable_array_iterator_names = clean_context["clean_callable_array_iterator_names"]
        clean_callable_dict_view_iterator_names = clean_context["clean_callable_dict_view_iterator_names"]
        legacy_callable_boundary_names = clean_context["legacy_callable_boundary_names"]
        if self._statement_dynamic_call_effect_summary(
            stmt,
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
            allow_clean_vref_dispatch=True,
        ).dynamic_call_boundary:
            return True
        if self._stmt_calls_explicit_exception_abi_function(
            stmt,
            current_func,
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
        ):
            return True
        if self._metadata_stmt_may_unwind_in_zero_cost_context(stmt, visiting):
            return True
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if self._metadata_expr_may_unwind_in_zero_cost_context(node, visiting):
                    return True
                if not isinstance(node, HirCall):
                    continue
                vref_names = self._vref_call_unwind_exception_names(node, visiting)
                if vref_names is not None:
                    if vref_names:
                        return True
                    continue
                if self._vref_dynamic_call_can_use_clean_abi(node):
                    return True
                targets = self._call_target_functions(node)
                if not targets:
                    if self._call_is_known_no_unwind_runtime_method(node):
                        continue
                    if self._call_is_known_no_unwind_ref_deref(node):
                        continue
                    return True
                for target in targets:
                    if self._function_may_unwind_in_zero_cost_context(target, visiting):
                        return True

        def branch_body_may_unwind(branch_body) -> bool:
            return self._body_may_unwind_in_zero_cost_context(
                branch_body,
                current_func,
                visiting,
                clean_callable_names=set(clean_callable_names),
                clean_callable_list_names=set(clean_callable_list_names),
                clean_callable_dict_names=set(clean_callable_dict_names),
                clean_callable_set_names=set(clean_callable_set_names),
                clean_callable_tuple_names=set(clean_callable_tuple_names),
                clean_callable_array_names=set(clean_callable_array_names),
                clean_callable_list_iterator_names=set(clean_callable_list_iterator_names),
                clean_callable_set_iterator_names=set(clean_callable_set_iterator_names),
                clean_callable_tuple_iterator_names=set(clean_callable_tuple_iterator_names),
                clean_callable_array_iterator_names=set(clean_callable_array_iterator_names),
                clean_callable_dict_view_iterator_names=set(clean_callable_dict_view_iterator_names),
                legacy_callable_boundary_names=set(legacy_callable_boundary_names),
            )

        if isinstance(stmt, HirIf):
            if branch_body_may_unwind(stmt.then_body):
                return True
            for _, elif_body in stmt.elif_clauses:
                if branch_body_may_unwind(elif_body):
                    return True
            return bool(stmt.else_body) and branch_body_may_unwind(stmt.else_body)
        if isinstance(stmt, HirMatch):
            return any(branch_body_may_unwind(case.body) for case in stmt.cases)
        if isinstance(stmt, HirWhile):
            return branch_body_may_unwind(stmt.body)
        if isinstance(stmt, HirFor):
            body_context = {
                "callable": set(clean_callable_names),
                "callable_list": set(clean_callable_list_names),
                "callable_dict": set(clean_callable_dict_names),
                "callable_set": set(clean_callable_set_names),
                "callable_tuple": set(clean_callable_tuple_names),
                "callable_array": set(clean_callable_array_names),
                "callable_list_iterator": set(clean_callable_list_iterator_names),
                "callable_set_iterator": set(clean_callable_set_iterator_names),
                "callable_tuple_iterator": set(clean_callable_tuple_iterator_names),
                "callable_array_iterator": set(clean_callable_array_iterator_names),
                "callable_dict_view_iterator": set(clean_callable_dict_view_iterator_names),
                "legacy_callable_boundary": set(),
                "vref_list_iterator": set(),
                "vref_dict_view_iterator": set(),
            }
            self._update_zero_cost_support_context_from_for_targets(stmt, body_context)
            return self._body_may_unwind_in_zero_cost_context(
                stmt.body,
                current_func,
                visiting,
                clean_callable_names=body_context["callable"],
                clean_callable_list_names=body_context["callable_list"],
                clean_callable_dict_names=body_context["callable_dict"],
                clean_callable_set_names=body_context["callable_set"],
                clean_callable_tuple_names=body_context["callable_tuple"],
                clean_callable_array_names=body_context["callable_array"],
                clean_callable_list_iterator_names=body_context["callable_list_iterator"],
                clean_callable_set_iterator_names=body_context["callable_set_iterator"],
                clean_callable_tuple_iterator_names=body_context["callable_tuple_iterator"],
                clean_callable_array_iterator_names=body_context["callable_array_iterator"],
                clean_callable_dict_view_iterator_names=body_context["callable_dict_view_iterator"],
                legacy_callable_boundary_names=body_context["legacy_callable_boundary"],
            )
        return False
