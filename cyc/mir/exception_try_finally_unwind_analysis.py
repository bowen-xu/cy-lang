"""Collect the set of exceptions that a combined try/except/finally structure may propagate."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirFunction,
    HirTry,
)
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState
from cyc.mir.exception_unwind_host import ExceptionUnwindHost
from cyc.mir.zero_cost_analysis_memo import remembered_analysis

__all__: list[str] = ["ExceptionTryFinallyUnwindAnalysisMixin"]


@remembered_analysis
def _remembered_try_unwind_exception_names(
    host: ExceptionUnwindHost,
    stmt: HirTry,
    current_func: HirFunction,
    visiting: ExceptionUnwindAnalysisState | set[int],
    *,
    clean_callable_names: set[str],
    clean_callable_list_names: set[str],
    clean_callable_dict_names: set[str],
    clean_callable_set_names: set[str],
    clean_callable_tuple_names: set[str],
    clean_callable_list_iterator_names: set[str],
    clean_callable_tuple_iterator_names: set[str],
    clean_callable_dict_view_iterator_names: set[str],
    legacy_callable_boundary_names: set[str],
) -> frozenset[str] | None:
    """Compute and memoize immutable unwind exception names for one ``HirTry``."""

    clean_context = {
        "clean_callable_names": clean_callable_names,
        "clean_callable_list_names": clean_callable_list_names,
        "clean_callable_dict_names": clean_callable_dict_names,
        "clean_callable_set_names": clean_callable_set_names,
        "clean_callable_tuple_names": clean_callable_tuple_names,
        "clean_callable_list_iterator_names": clean_callable_list_iterator_names,
        "clean_callable_tuple_iterator_names": clean_callable_tuple_iterator_names,
        "clean_callable_dict_view_iterator_names": (
            clean_callable_dict_view_iterator_names
        ),
    }
    if stmt.finally_body:
        finally_result = host._try_finally_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting,
            **clean_context,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        return None if finally_result is None else frozenset(finally_result)
    if not stmt.except_clauses or not host._try_supports_zero_cost_fast_path(
        stmt,
        current_func=current_func,
        visiting=visiting,
        **clean_context,
        legacy_callable_boundary_names=legacy_callable_boundary_names,
    ):
        return None
    body_names = host._body_unwind_exception_names_in_zero_cost_context(
        stmt.body,
        current_func,
        visiting,
        clean_callable_names=clean_callable_names,
        clean_callable_list_names=clean_callable_list_names,
        clean_callable_dict_names=clean_callable_dict_names,
        clean_callable_set_names=clean_callable_set_names,
        clean_callable_tuple_names=clean_callable_tuple_names,
        clean_callable_list_iterator_names=clean_callable_list_iterator_names,
        clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
        clean_callable_dict_view_iterator_names=(
            clean_callable_dict_view_iterator_names
        ),
        legacy_callable_boundary_names=legacy_callable_boundary_names,
    )
    if body_names is None:
        return None
    try_body_names = set(body_names)
    uncaught = {
        exact_name
        for exact_name in try_body_names
        if not host._exception_type_name_matches_any_catch(
            exact_name, stmt.except_clauses
        )
    }
    except_names: set[str] = set()
    for caught_name, as_name, except_body in stmt.except_clauses:
        if caught_name == "BaseException":
            bare_raise_names = set(try_body_names)
        else:
            bare_raise_names = {
                exact_name
                for exact_name in try_body_names
                if host._exception_type_name_matches_catch(exact_name, caught_name)
            }
        record_view_reraise_names: set[str] = set()
        if as_name:
            record_view_aliases = host._except_binding_record_view_alias_info(
                as_name,
                except_body,
                payload_field_allowed=(
                    host._zero_cost_payload_field_allowed_for_catch_binding(
                        caught_name,
                        as_name,
                        except_body,
                        try_body_names,
                    )
                ),
                direct_alias_payload_field_allowed=True,
            )[0]
            record_view_reraise_names = {as_name, *record_view_aliases}
        clause_names = host._body_unwind_exception_names_in_zero_cost_context(
            except_body,
            current_func,
            visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_dict_view_iterator_names=(
                clean_callable_dict_view_iterator_names
            ),
            legacy_callable_boundary_names=legacy_callable_boundary_names,
            bare_raise_exception_names=bare_raise_names,
            record_view_reraise_names=record_view_reraise_names,
            record_view_container_names=set(),
        )
        if clause_names is None:
            return None
        except_names.update(clause_names)
    return frozenset(uncaught | except_names)


class ExceptionTryFinallyUnwindAnalysisMixin:
    """Handle union semantics of unwind sets for try/except and try/finally."""

    def _try_unwind_exception_names_in_zero_cost_context(
        self: ExceptionUnwindHost,
        stmt: HirTry,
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
    ) -> set[str] | None:
        # The current try/except path does not yet consume array or set/array iterator proofs.
        del clean_callable_array_names
        del clean_callable_set_iterator_names
        del clean_callable_array_iterator_names
        if (
            clean_callable_names is not None
            and clean_callable_list_names is not None
            and clean_callable_dict_names is not None
            and clean_callable_set_names is not None
            and clean_callable_tuple_names is not None
            and clean_callable_list_iterator_names is not None
            and clean_callable_tuple_iterator_names is not None
            and clean_callable_dict_view_iterator_names is not None
        ):
            clean_context = {
                "clean_callable_names": set(clean_callable_names),
                "clean_callable_list_names": set(clean_callable_list_names),
                "clean_callable_dict_names": set(clean_callable_dict_names),
                "clean_callable_set_names": set(clean_callable_set_names),
                "clean_callable_tuple_names": set(clean_callable_tuple_names),
                "clean_callable_list_iterator_names": set(
                    clean_callable_list_iterator_names
                ),
                "clean_callable_tuple_iterator_names": set(
                    clean_callable_tuple_iterator_names
                ),
                "clean_callable_dict_view_iterator_names": set(
                    clean_callable_dict_view_iterator_names
                ),
            }
        else:
            # Recursive unwind callers typically supply all proof sets; only walk the
            # enclosing function body when at least one proof set was omitted.
            base_context = self._clean_callable_context_before_try(stmt, current_func)
            clean_context = {
                "clean_callable_names": (
                    set(base_context["clean_callable_names"])
                    if clean_callable_names is None
                    else set(clean_callable_names)
                ),
                "clean_callable_list_names": (
                    set(base_context["clean_callable_list_names"])
                    if clean_callable_list_names is None
                    else set(clean_callable_list_names)
                ),
                "clean_callable_dict_names": (
                    set(base_context["clean_callable_dict_names"])
                    if clean_callable_dict_names is None
                    else set(clean_callable_dict_names)
                ),
                "clean_callable_set_names": (
                    set(base_context["clean_callable_set_names"])
                    if clean_callable_set_names is None
                    else set(clean_callable_set_names)
                ),
                "clean_callable_tuple_names": (
                    set(base_context["clean_callable_tuple_names"])
                    if clean_callable_tuple_names is None
                    else set(clean_callable_tuple_names)
                ),
                "clean_callable_list_iterator_names": (
                    set(base_context["clean_callable_list_iterator_names"])
                    if clean_callable_list_iterator_names is None
                    else set(clean_callable_list_iterator_names)
                ),
                "clean_callable_tuple_iterator_names": (
                    set(base_context["clean_callable_tuple_iterator_names"])
                    if clean_callable_tuple_iterator_names is None
                    else set(clean_callable_tuple_iterator_names)
                ),
                "clean_callable_dict_view_iterator_names": (
                    set(base_context["clean_callable_dict_view_iterator_names"])
                    if clean_callable_dict_view_iterator_names is None
                    else set(clean_callable_dict_view_iterator_names)
                ),
            }
        resolved_legacy_names: set[str] = (
            set()
            if legacy_callable_boundary_names is None
            else set(legacy_callable_boundary_names)
        )
        remembered = _remembered_try_unwind_exception_names(
            self,
            stmt,
            current_func,
            visiting,
            **clean_context,
            legacy_callable_boundary_names=resolved_legacy_names,
        )
        return None if remembered is None else set(remembered)

    def _try_finally_unwind_exception_names_in_zero_cost_context(
        self: ExceptionUnwindHost,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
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
        # The existing finally support helper interface does not consume these three proof kinds.
        del clean_callable_array_names
        del clean_callable_set_iterator_names
        del clean_callable_array_iterator_names
        supports_zero_cost_finally = (
            self._try_finally_supports_zero_cost_unwind_cleanup(
                stmt,
                current_func=current_func,
                visiting=visiting,
            )
        )
        if not supports_zero_cost_finally:
            supports_zero_cost_finally = (
                self._try_finally_supports_zero_cost_return_cleanup(
                    stmt,
                    current_func=current_func,
                    visiting=visiting,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                )
            )
        if not supports_zero_cost_finally:
            supports_zero_cost_finally = (
                self._try_finally_supports_zero_cost_loop_exit_cleanup(
                    stmt,
                    current_func=current_func,
                    visiting=visiting,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                )
            )
        if not supports_zero_cost_finally:
            return None
        finally_names = self._body_unwind_exception_names_in_zero_cost_context(
            stmt.finally_body,
            current_func,
            visiting,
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
        if finally_names is None:
            return None
        if self._finally_body_always_exits(stmt.finally_body):
            return finally_names
        body_names = self._body_unwind_exception_names_in_zero_cost_context(
            stmt.body,
            current_func,
            visiting,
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
        if body_names is None:
            return None
        return body_names | finally_names
