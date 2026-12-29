"""Analyze exception propagation relationships between nested try blocks and outer catches."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirCall,
    HirFunction,
    HirStatement,
    HirTry,
)
from cyc.mir.exception_flow_contract import (
    ExceptionClause,
    ExceptionUnwindAnalysisState,
)
from cyc.mir.exception_unwind_host import ExceptionUnwindHost
from cyc.mir.lowering_session_facade import MirLoweringSessionFacade
from cyc.mir.zero_cost_analysis_memo import remembered_analysis

__all__: list[str] = ["ExceptionNestedTryUnwindAnalysisMixin"]


def _is_destructor_method(func: HirFunction) -> bool:
    """Report whether an HIR function is a class ``__del__`` destructor method."""

    name = func.symbol_identity.source_name or func.source_name or func.name
    if name != "__del__":
        return False
    if func.symbol_identity.owner_name:
        return True
    return bool(func.params and func.params[0].name == "self")


def _compute_function_body_and_parameter_unwind_names(
    host: ExceptionUnwindHost,
    current_func: HirFunction,
    visiting: ExceptionUnwindAnalysisState | set[int],
) -> frozenset[str] | None:
    """Compute body and parameter-copy unwind names for ``current_func``."""

    names = host._body_unwind_exception_names_in_zero_cost_context(
        current_func.body, current_func, visiting
    )
    if names is None:
        return None
    result = set(names)
    # Value parameter copies happen before the function body, so catches inside the body
    # cannot swallow their exceptions.
    for param in current_func.params:
        if param.class_assign_function is None:
            continue
        targets = host._metadata_targets_unwind_exception_names(
            [param.class_assign_function], visiting, current_func=current_func
        )
        if targets is None:
            return None
        result.update(targets)
        # Default arguments are evaluated before the function body; do not miss their
        # exceptions or route them to body catches.
        for argument in param.class_assign_arguments:
            argument_names = host._expr_call_unwind_exception_names(
                argument,
                visiting,
                current_func=current_func,
                allow_clean_callable_calls=True,
            )
            if argument_names is None:
                return None
            result.update(argument_names)
    return frozenset(result)


@remembered_analysis
def _cached_function_body_and_parameter_unwind_names(
    host: ExceptionUnwindHost,
    current_func: HirFunction,
    visiting: ExceptionUnwindAnalysisState | set[int],
) -> frozenset[str] | None:
    """Memoize body and parameter-copy unwind names for ``current_func``."""

    return _compute_function_body_and_parameter_unwind_names(
        host, current_func, visiting
    )


def _compute_stmt_call_unwinds_are_caught(
    host: ExceptionUnwindHost,
    stmt: HirStatement,
    except_clauses: list[ExceptionClause],
    visiting: ExceptionUnwindAnalysisState | set[int],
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
) -> bool:
    """Report whether every unwinding call in ``stmt`` is caught by ``except_clauses``."""

    saw_call = False
    for expr in host._stmt_expressions(stmt):
        for node in host._walk_expressions(expr):
            if not isinstance(node, HirCall):
                continue
            saw_call = True
            thrown_names = host._call_unwind_exception_names_in_zero_cost_context(
                node,
                visiting,
                current_func=current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=(
                    clean_callable_list_iterator_names
                ),
                clean_callable_set_iterator_names=(
                    clean_callable_set_iterator_names
                ),
                clean_callable_tuple_iterator_names=(
                    clean_callable_tuple_iterator_names
                ),
                clean_callable_array_iterator_names=(
                    clean_callable_array_iterator_names
                ),
                clean_callable_dict_view_iterator_names=(
                    clean_callable_dict_view_iterator_names
                ),
            )
            if thrown_names is None:
                if host._except_clauses_have_catch_all(except_clauses):
                    continue
                return False
            if not all(
                host._exception_type_name_matches_any_catch(
                    exact_name, except_clauses
                )
                for exact_name in thrown_names
            ):
                return False
    return saw_call


@remembered_analysis
def _cached_stmt_call_unwinds_are_caught(
    host: ExceptionUnwindHost,
    stmt: HirStatement,
    except_clauses: list[ExceptionClause],
    visiting: ExceptionUnwindAnalysisState | set[int],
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
) -> bool:
    """Memoize catch-coverage proof for unwinding calls inside ``stmt``."""

    return _compute_stmt_call_unwinds_are_caught(
        host,
        stmt,
        except_clauses,
        visiting,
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
        clean_callable_dict_view_iterator_names=(
            clean_callable_dict_view_iterator_names
        ),
    )


class ExceptionNestedTryUnwindAnalysisMixin:
    """Prove whether exceptions from a nested try are fully covered by the specified catch set."""

    def _nested_try_unwinds_are_caught_by_except_clauses(
        self: ExceptionUnwindHost,
        stmt: HirTry,
        except_clauses: list[ExceptionClause],
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool:
        thrown_names = self._try_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting,
        )
        if thrown_names is None:
            return False
        return all(
            self._exception_type_name_matches_any_catch(exact_name, except_clauses)
            for exact_name in thrown_names
        )

    def _nested_try_does_not_unwind_in_zero_cost_context(
        self: ExceptionUnwindHost,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool:
        thrown_names = self._try_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting,
        )
        return thrown_names == set()

    def _nested_try_unwind_can_leave_zero_cost_catch_body(
        self: ExceptionUnwindHost,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool:
        # Payload cleanup is deferred to the active catch-cleanup layout when
        # the nested try's unmatched exception leaves the catch body.
        if stmt.finally_body:
            return False
        if not stmt.except_clauses:
            return False
        effect = self._try_exception_effect_summary(
            stmt,
            current_func,
            visiting,
        )
        return effect.may_unwind

    def _stmt_call_unwinds_are_caught_by_except_clauses(
        self: ExceptionUnwindHost,
        stmt: HirStatement,
        except_clauses: list[ExceptionClause],
        visiting: ExceptionUnwindAnalysisState | set[int],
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
    ) -> bool:
        owner: object = self
        runner = (
            _cached_stmt_call_unwinds_are_caught
            if isinstance(owner, MirLoweringSessionFacade)
            else _compute_stmt_call_unwinds_are_caught
        )
        return runner(
            self,
            stmt,
            except_clauses,
            visiting,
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
            clean_callable_dict_view_iterator_names=(
                clean_callable_dict_view_iterator_names
            ),
        )

    def _except_clauses_have_catch_all(
        self: ExceptionUnwindHost,
        except_clauses: list[ExceptionClause],
    ) -> bool:
        return any(
            caught_name == "BaseException" for caught_name, _, _ in except_clauses
        )

    def _function_unwind_exception_names_in_zero_cost_context(
        self: ExceptionUnwindHost,
        func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None:
        if _is_destructor_method(func):
            # __del__ swallows uncaught exceptions at its own exit and reports them to stderr; callers do not observe propagation.
            return set()
        if id(func) in visiting:
            # Recursive edges add no new exceptions; remaining paths in the function body continue accumulating thrown types.
            return set()
        if func.is_ellipsis_body:
            return None
        if self._function_is_unsupported_exception_abi_boundary(func):
            return None
        visiting.add(id(func))
        try:
            return self._function_body_and_parameter_unwind_exception_names(
                func, visiting
            )
        finally:
            visiting.remove(id(func))

    def _function_body_and_parameter_unwind_exception_names(
        self: ExceptionUnwindHost,
        func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None:
        """Combine function body effects with parameter-copy effects before body entry."""

        owner: object = self
        runner = (
            _cached_function_body_and_parameter_unwind_names
            if isinstance(owner, MirLoweringSessionFacade)
            else _compute_function_body_and_parameter_unwind_names
        )
        cached = runner(self, func, visiting)
        return None if cached is None else set(cached)
