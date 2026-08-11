"""Exception lowering 的 finally_fast_path 职责分片 5。"""

from __future__ import annotations

from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionFinallyReturnAnalysisMixin"]

from cyc.hir.exception_effects import CatchExitEffect
from cyc.hir.nodes import (
    HirBreak,
    HirContinue,
    HirDel,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
)
from cyc.mir.exception_contract import TryCallableContext


class ExceptionFinallyReturnAnalysisMixin:
    """封装 finally_fast_path 相关的 zero-cost EH 行为。"""

    def _try_finally_return_body_supports_zero_cost(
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
        if current_func is None:
            return False, False
        body_effect = self._control_flow_exception_effect_summary(body)
        saw_return = CatchExitEffect.RETURN in body_effect.catch_exit_effects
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
        context = TryCallableContext.from_normalized_context(
            clean_context,
            clean_context["legacy_callable_boundary_names"],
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
        for nested in body:
            if isinstance(nested, HirReturn):
                if (
                    self._stmt_contains_call_expr(nested)
                    and not self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                        nested,
                        current_func=current_func,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_set_names=clean_callable_set_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                        clean_callable_array_names=clean_callable_array_names,
                        clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                        legacy_callable_boundary_names=legacy_callable_boundary_names,
                    )
                ):
                    return False, saw_return
                saw_return = True
                continue
            if isinstance(nested, HirTry):
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                    nested, current_func, visiting
                ):
                    continue
                if self._nested_try_has_supported_return_control_flow(
                    nested, current_func, visiting
                ):
                    saw_return = True
                    continue
                return False, saw_return
            if isinstance(nested, HirIf):
                branch_bodies = [nested.then_body]
                branch_bodies.extend(elif_body for _, elif_body in nested.elif_clauses)
                if nested.else_body:
                    branch_bodies.append(nested.else_body)
                for branch_body in branch_bodies:
                    branch_context = context.copy()
                    supported, branch_saw = (
                        self._try_finally_return_body_supports_zero_cost(
                            branch_body,
                            current_func,
                            visiting,
                            **branch_context.as_mutable_support_kwargs(),
                        )
                    )
                    if not supported:
                        return False, saw_return
                    saw_return = saw_return or branch_saw
                continue
            if isinstance(nested, HirMatch):
                for case in nested.cases:
                    case_context = context.copy()
                    supported, branch_saw = (
                        self._try_finally_return_body_supports_zero_cost(
                            case.body,
                            current_func,
                            visiting,
                            **case_context.as_mutable_support_kwargs(),
                        )
                    )
                    if not supported:
                        return False, saw_return
                    saw_return = saw_return or branch_saw
                continue
            if isinstance(nested, HirFor):
                if self._statement_dynamic_call_effect_summary(
                    nested,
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
                    return False, saw_return
                if self._stmt_calls_explicit_exception_abi_function(
                    nested,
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
                    return False, saw_return
                loop_context = context.copy()
                self._update_finally_return_loop_context(nested, loop_context)
                supported, branch_saw = (
                    self._try_finally_return_body_supports_zero_cost(
                        nested.body,
                        current_func,
                        visiting,
                        **loop_context.as_mutable_support_kwargs(),
                    )
                )
                if not supported:
                    return False, saw_return
                saw_return = saw_return or branch_saw
                continue
            if isinstance(
                nested, (HirRaise, HirBreak, HirContinue, HirWhile, HirFunction)
            ):
                return False, saw_return
            if isinstance(
                nested, HirVarDecl
            ) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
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
                return False, saw_return
            if isinstance(
                nested, HirDel
            ) and not self._del_stmt_supports_zero_cost_fast_path(nested):
                return False, saw_return
            self._update_clean_callable_context_from_stmt(
                nested,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
            )
            self._update_legacy_callable_boundary_context_from_stmt(
                nested, legacy_callable_boundary_names
            )
            if self._stmt_contains_call_expr(nested):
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
                    continue
                if self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                    nested,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ):
                    continue
                return False, saw_return
        return True, saw_return

    def _update_finally_return_loop_context(
        self: ExceptionFinallyHost,
        stmt: HirFor,
        context: TryCallableContext,
    ) -> None:
        """将 finally-return 扫描所需的 for target 证明加入循环体路径。"""

        names = context.clean_callable_names
        names.update(
            self._clean_callable_targets_from_list_loop(
                stmt,
                context.clean_callable_list_names,
                context.clean_callable_tuple_names,
                context.clean_callable_dict_names,
            )
        )
        names.update(
            self._clean_callable_targets_from_set_loop(
                stmt, context.clean_callable_set_names
            )
        )
        names.update(
            self._clean_callable_targets_from_tuple_loop(
                stmt, context.clean_callable_tuple_names
            )
        )
        names.update(
            self._clean_callable_targets_from_array_loop(
                stmt, context.clean_callable_array_names
            )
        )
        names.update(
            self._clean_callable_targets_from_list_iterator_loop(
                stmt,
                context.clean_callable_list_iterator_names,
            )
        )
        names.update(
            self._clean_callable_targets_from_set_iterator_loop(
                stmt,
                context.clean_callable_set_iterator_names,
            )
        )
        names.update(
            self._clean_callable_targets_from_tuple_iterator_loop(
                stmt,
                context.clean_callable_tuple_names,
                context.clean_callable_tuple_iterator_names,
            )
        )
        names.update(
            self._clean_callable_targets_from_array_iterator_loop(
                stmt,
                context.clean_callable_array_names,
                context.clean_callable_array_iterator_names,
            )
        )
        names.update(
            self._clean_callable_targets_from_dict_view_loop(
                stmt,
                context.clean_callable_dict_names,
            )
        )
        names.update(
            self._clean_callable_targets_from_dict_view_iterator_loop(
                stmt,
                context.clean_callable_dict_names,
                context.clean_callable_dict_view_iterator_names,
            )
        )
