"""Analyze exception propagation in a zero-cost context by statement kind."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirRaise,
    HirStatement,
    HirTry,
    HirWhile,
)
from cyc.mir.exception_contract import TryCallableContext
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState
from cyc.mir.exception_unwind_host import ExceptionUnwindHost

__all__: list[str] = ["ExceptionStatementUnwindAnalysisMixin"]


class ExceptionStatementUnwindAnalysisMixin:
    """Summarize the set of exceptions that a statement and its control-flow branches may propagate."""

    def _raise_stmt_unwind_exception_names(
        self: ExceptionUnwindHost,
        stmt: HirRaise,
        *,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        context: TryCallableContext,
        bare_raise_exception_names: set[str] | None,
        record_view_reraise_names: set[str],
        record_view_container_names: set[str],
    ) -> set[str] | None:
        """Analyze the bare, user-exception, and exact-exception paths of a raise statement."""
        if stmt.expr is None:
            return (
                None
                if bare_raise_exception_names is None
                else set(bare_raise_exception_names)
            )
        if (
            bare_raise_exception_names is not None
            and self._stmt_is_exception_record_view_reraise(
                stmt,
                record_view_reraise_names,
                record_view_container_names,
            )
        ):
            return set(bare_raise_exception_names)
        if self._is_user_exception_object_raise(stmt):
            class_name = stmt.raise_metadata.object_class_name
            expr_names = self._raise_expr_unwind_exception_names(
                stmt,
                visiting,
                current_func=current_func,
                **context.as_mutable_support_kwargs(),
            )
            if class_name is None or expr_names is None:
                return None
            return {class_name} | expr_names
        if not self._raise_supports_zero_cost_fast_path(
            stmt,
            visiting=visiting,
            current_func=current_func,
            **context.as_mutable_support_kwargs(),
        ):
            return None
        exact_name = self._zero_cost_raise_exact_exception_name(stmt)
        if exact_name is None:
            return None
        expr_names = self._raise_expr_unwind_exception_names(
            stmt,
            visiting,
            current_func=current_func,
            **context.as_mutable_support_kwargs(),
        )
        if expr_names is None:
            return None
        return {exact_name} | expr_names

    def _nested_stmt_unwind_exception_names(
        self: ExceptionUnwindHost,
        stmt: HirStatement,
        *,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        context: TryCallableContext,
        bare_raise_exception_names: set[str] | None,
    ) -> set[str] | None:
        """Recursively scan if/match/loop sub-bodies and merge common clean proofs after conditional branches."""
        names: set[str] = set()
        if isinstance(stmt, HirIf):
            branch_bodies = [stmt.then_body]
            branch_bodies.extend(elif_body for _, elif_body in stmt.elif_clauses)
            if stmt.else_body:
                branch_bodies.append(stmt.else_body)
            branch_contexts: list[TryCallableContext] = []
            for branch_body in branch_bodies:
                branch_context = context.copy()
                branch_names = self._body_unwind_exception_names_in_zero_cost_context(
                    branch_body,
                    current_func,
                    visiting,
                    **branch_context.as_mutable_support_kwargs(),
                    bare_raise_exception_names=bare_raise_exception_names,
                )
                if branch_names is None:
                    return None
                names.update(branch_names)
                branch_contexts.append(branch_context)
            if not stmt.else_body:
                branch_contexts.append(context.copy())
            context.retain_common_proofs(branch_contexts)
            return names
        if isinstance(stmt, HirMatch):
            for case in stmt.cases:
                case_context = context.copy()
                self._update_zero_cost_support_context_from_match_case(
                    case,
                    case_context.as_zero_cost_support_context(),
                )
                case_names = self._body_unwind_exception_names_in_zero_cost_context(
                    case.body,
                    current_func,
                    visiting,
                    **case_context.as_mutable_support_kwargs(),
                    bare_raise_exception_names=bare_raise_exception_names,
                )
                if case_names is None:
                    return None
                names.update(case_names)
            return names
        if isinstance(stmt, HirWhile):
            body_context = context.copy()
            body_names = self._body_unwind_exception_names_in_zero_cost_context(
                stmt.body,
                current_func,
                visiting,
                **body_context.as_mutable_support_kwargs(),
                bare_raise_exception_names=bare_raise_exception_names,
            )
            return None if body_names is None else set(body_names)
        if isinstance(stmt, HirFor):
            body_context = context.copy()
            self._update_zero_cost_support_context_from_for_targets(
                stmt,
                body_context.as_zero_cost_support_context(),
            )
            body_names = self._body_unwind_exception_names_in_zero_cost_context(
                stmt.body,
                current_func,
                visiting,
                **body_context.as_mutable_support_kwargs(),
                bare_raise_exception_names=bare_raise_exception_names,
            )
            return None if body_names is None else set(body_names)
        return names

    def _stmt_unwind_exception_names_in_zero_cost_context(
        self: ExceptionUnwindHost,
        stmt: HirStatement,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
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
        bare_raise_exception_names: set[str] | None = None,
        record_view_reraise_names: set[str] | None = None,
        record_view_container_names: set[str] | None = None,
    ) -> set[str] | None:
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
        legacy_callable_boundary_names = (
            legacy_callable_boundary_names
            if legacy_callable_boundary_names is not None
            else set()
        )
        record_view_reraise_names = (
            set() if record_view_reraise_names is None else record_view_reraise_names
        )
        record_view_container_names = (
            set()
            if record_view_container_names is None
            else record_view_container_names
        )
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
        if isinstance(stmt, HirRaise):
            return self._raise_stmt_unwind_exception_names(
                stmt,
                current_func=current_func,
                visiting=visiting,
                context=context,
                bare_raise_exception_names=bare_raise_exception_names,
                record_view_reraise_names=record_view_reraise_names,
                record_view_container_names=record_view_container_names,
            )
        if isinstance(stmt, HirTry):
            if self._try_finally_supports_zero_cost_normal_only(
                stmt, current_func=current_func, visiting=visiting
            ):
                return set()
            if self._try_finally_supports_zero_cost_no_unwind_control_flow(
                stmt, current_func, visiting
            ):
                return set()
            return self._try_unwind_exception_names_in_zero_cost_context(
                stmt, current_func, visiting
            )
        if self._statement_dynamic_call_effect_summary(
            stmt,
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
            allow_clean_vref_dispatch=True,
        ).dynamic_call_boundary:
            return None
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
            return None
        expr_names = self._stmt_call_unwind_exception_names(
            stmt,
            visiting,
            current_func=current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        if expr_names is None:
            return None
        names = set(expr_names)
        nested_names = self._nested_stmt_unwind_exception_names(
            stmt,
            current_func=current_func,
            visiting=visiting,
            context=context,
            bare_raise_exception_names=bare_raise_exception_names,
        )
        if nested_names is None:
            return None
        names.update(nested_names)
        return names
