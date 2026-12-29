"""Responsibility slice 6 of finally_fast_path for exception lowering."""

from __future__ import annotations

from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionFinallyLoopAnalysisMixin"]

from cyc.hir.exception_effects import CatchExitEffect
from cyc.hir.nodes import (
    HirBreak,
    HirCall,
    HirClass,
    HirContinue,
    HirDel,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirNameRef,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
)
from cyc.mir.exception_contract import TryCallableContext


class ExceptionFinallyLoopAnalysisMixin:
    """Encapsulate zero-cost EH behavior for finally_fast_path."""

    def _try_finally_loop_exit_branch_supports_zero_cost(
        self: ExceptionFinallyHost,
        body: list[HirStatement],
        current_func: HirFunction | None,
        visiting: set[int] | None,
        context: TryCallableContext,
    ) -> tuple[bool, bool]:
        """Recursively scan a finally-loop sub-body with the branch-entry clean-context."""
        return self._try_finally_loop_exit_body_supports_zero_cost(
            body,
            current_func,
            visiting,
            **context.as_mutable_support_kwargs(),
        )

    def _try_finally_loop_exit_leaf_supports_zero_cost(
        self: ExceptionFinallyHost,
        nested: HirStatement,
        current_func: HirFunction | None,
        visiting: set[int] | None,
        context: TryCallableContext,
    ) -> bool:
        """Check a finally-loop statement without control-flow sub-bodies and its call boundaries."""
        if isinstance(
            nested, HirVarDecl
        ) and not self._var_decl_supports_zero_cost_fast_path(
            nested,
            current_func,
            **context.as_mutable_support_kwargs(),
        ):
            return False
        if isinstance(
            nested, HirDel
        ) and not self._del_stmt_supports_zero_cost_fast_path(nested):
            return False
        self._update_clean_callable_context_from_stmt(
            nested,
            context.clean_callable_names,
            clean_callable_list_names=context.clean_callable_list_names,
            clean_callable_dict_names=context.clean_callable_dict_names,
            clean_callable_set_names=context.clean_callable_set_names,
            clean_callable_tuple_names=context.clean_callable_tuple_names,
            clean_callable_array_names=context.clean_callable_array_names,
            clean_callable_list_iterator_names=context.clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=context.clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=context.clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=context.clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=context.clean_callable_dict_view_iterator_names,
        )
        self._update_legacy_callable_boundary_context_from_stmt(
            nested,
            context.legacy_callable_boundary_names,
        )
        if not self._stmt_contains_call_expr(nested):
            return True
        if (
            isinstance(nested, HirVarDecl)
            and self._local_exact_class_value_decl_supports_zero_cost_fast_path(
                nested,
                nested.type_annotation or nested.resolved_type,
            )
            and not self._local_exact_class_value_decl_initializer_may_unwind(
                nested, visiting
            )
        ):
            return True
        return self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
            nested,
            current_func=current_func,
            clean_callable_names=context.clean_callable_names,
            clean_callable_list_names=context.clean_callable_list_names,
            clean_callable_dict_names=context.clean_callable_dict_names,
            clean_callable_set_names=context.clean_callable_set_names,
            clean_callable_tuple_names=context.clean_callable_tuple_names,
            clean_callable_array_names=context.clean_callable_array_names,
            clean_callable_array_iterator_names=context.clean_callable_array_iterator_names,
            legacy_callable_boundary_names=context.legacy_callable_boundary_names,
        )

    def _local_exact_class_value_decl_initializer_may_unwind(
        self: ExceptionFinallyHost,
        stmt: HirVarDecl,
        visiting: set[int] | None,
    ) -> bool:
        initializer = stmt.initializer
        if not isinstance(initializer, HirCall) or not isinstance(
            initializer.callee, HirNameRef
        ):
            return True
        target = initializer.callee.resolved_def
        if isinstance(target, HirVarDecl):
            target = target.class_alias_target
        if not isinstance(target, HirClass):
            return True
        for arg in [*initializer.args, *initializer.kwargs.values()]:
            if self._expr_may_unwind_before_assignment_completes(
                arg, visiting or set()
            ):
                return True
        targets = self._call_target_functions(initializer)
        if not targets:
            return False
        active_visiting: set[int] = set() if visiting is None else visiting
        return any(
            self._function_exception_effect_summary(
                target_func,
                active_visiting,
            ).may_unwind
            for target_func in targets
        )

    def _try_finally_loop_exit_body_supports_zero_cost(
        self: ExceptionFinallyHost,
        body: list[HirStatement],
        current_func: HirFunction | None,
        visiting: set[int] | None,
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
    ) -> tuple[bool, bool]:
        body_effect = self._control_flow_exception_effect_summary(body)
        saw_loop_exit = bool(
            body_effect.catch_exit_effects.intersection(
                {CatchExitEffect.BREAK, CatchExitEffect.CONTINUE}
            )
        )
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
        clean_callable_list_iterator_names = clean_context[
            "clean_callable_list_iterator_names"
        ]
        clean_callable_set_iterator_names = clean_context[
            "clean_callable_set_iterator_names"
        ]
        clean_callable_tuple_iterator_names = clean_context[
            "clean_callable_tuple_iterator_names"
        ]
        clean_callable_array_iterator_names = clean_context[
            "clean_callable_array_iterator_names"
        ]
        clean_callable_dict_view_iterator_names = clean_context[
            "clean_callable_dict_view_iterator_names"
        ]
        legacy_callable_boundary_names = clean_context["legacy_callable_boundary_names"]
        context = TryCallableContext.from_normalized_context(
            clean_context,
            legacy_callable_boundary_names,
        )
        for nested in body:
            if isinstance(nested, (HirBreak, HirContinue)):
                saw_loop_exit = True
                continue
            if isinstance(nested, HirTry):
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                    nested, current_func, visiting
                ):
                    continue
                if self._nested_try_has_supported_loop_exit_control_flow(
                    nested, current_func, visiting
                ):
                    saw_loop_exit = True
                    continue
                return False, saw_loop_exit
            if isinstance(nested, HirIf):
                supported, branch_saw = self._try_finally_loop_exit_branch_supports_zero_cost(
                    nested.then_body,
                    current_func,
                    visiting,
                    context.copy(),
                )
                if not supported:
                    return False, saw_loop_exit
                saw_loop_exit = saw_loop_exit or branch_saw
                for _, elif_body in nested.elif_clauses:
                    supported, branch_saw = self._try_finally_loop_exit_branch_supports_zero_cost(
                        elif_body,
                        current_func,
                        visiting,
                        context.copy(),
                    )
                    if not supported:
                        return False, saw_loop_exit
                    saw_loop_exit = saw_loop_exit or branch_saw
                if nested.else_body:
                    supported, branch_saw = self._try_finally_loop_exit_branch_supports_zero_cost(
                        nested.else_body,
                        current_func,
                        visiting,
                        context.copy(),
                    )
                    if not supported:
                        return False, saw_loop_exit
                    saw_loop_exit = saw_loop_exit or branch_saw
                continue
            if isinstance(nested, HirMatch):
                for case in nested.cases:
                    supported, branch_saw = self._try_finally_loop_exit_branch_supports_zero_cost(
                        case.body,
                        current_func,
                        visiting,
                        context.copy(),
                    )
                    if not supported:
                        return False, saw_loop_exit
                    saw_loop_exit = saw_loop_exit or branch_saw
                continue
            if isinstance(nested, HirFunction):
                continue
            if isinstance(nested, (HirRaise, HirReturn, HirFor, HirWhile)):
                return False, saw_loop_exit
            context = TryCallableContext(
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
            if not self._try_finally_loop_exit_leaf_supports_zero_cost(
                nested,
                current_func,
                visiting,
                context,
            ):
                return False, saw_loop_exit
        return True, saw_loop_exit
