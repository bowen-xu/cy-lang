"""Exception lowering 的 unwind_analysis 职责分片 4。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirFunction,
    HirIf,
    HirMatch,
    HirTry,
)

class _ExceptionLoweringUnwindAnalysis04:
    """封装 unwind_analysis 相关的 zero-cost EH 行为。"""

    def _walk_try_body_statements_skipping_caught_nested_try(
        self,
        body,
        except_clauses,
        current_func: HirFunction,
        visiting: set[int],
    ):
        for stmt in body:
            yield stmt
            if isinstance(stmt, HirTry):
                if self._nested_try_unwinds_are_caught_by_except_clauses(
                    stmt,
                    except_clauses,
                    current_func,
                    visiting,
                ):
                    continue
                yield from self._walk_statements(stmt.body)
                for _, _, except_body in stmt.except_clauses:
                    yield from self._walk_statements(except_body)
                yield from self._walk_statements(stmt.finally_body)
            elif isinstance(stmt, HirIf):
                yield from self._walk_try_body_statements_skipping_caught_nested_try(
                    stmt.then_body,
                    except_clauses,
                    current_func,
                    visiting,
                )
                for _, elif_body in stmt.elif_clauses:
                    yield from self._walk_try_body_statements_skipping_caught_nested_try(
                        elif_body,
                        except_clauses,
                        current_func,
                        visiting,
                    )
                if stmt.else_body:
                    yield from self._walk_try_body_statements_skipping_caught_nested_try(
                        stmt.else_body,
                        except_clauses,
                        current_func,
                        visiting,
                    )
            elif isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    yield from self._walk_try_body_statements_skipping_caught_nested_try(
                        case.body,
                        except_clauses,
                        current_func,
                        visiting,
                    )

    def _walk_try_body_statements_skipping_zero_cost_nested_try(
        self,
        body,
        current_func: HirFunction,
        visiting: set[int],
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
    ):
        for stmt in body:
            yield stmt
            if isinstance(stmt, HirTry):
                if self._nested_try_can_be_lowered_in_zero_cost_try_body(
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
                    continue
                yield from self._walk_statements(stmt.body)
                for _, _, except_body in stmt.except_clauses:
                    yield from self._walk_statements(except_body)
                yield from self._walk_statements(stmt.finally_body)
            elif isinstance(stmt, HirIf):
                yield from self._walk_try_body_statements_skipping_zero_cost_nested_try(
                    stmt.then_body,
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
                )
                for _, elif_body in stmt.elif_clauses:
                    yield from self._walk_try_body_statements_skipping_zero_cost_nested_try(
                        elif_body,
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
                    )
                if stmt.else_body:
                    yield from self._walk_try_body_statements_skipping_zero_cost_nested_try(
                        stmt.else_body,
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
                    )
            elif isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    yield from self._walk_try_body_statements_skipping_zero_cost_nested_try(
                        case.body,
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
                    )

    def _nested_try_can_be_lowered_in_zero_cost_try_body(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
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
    ) -> bool:
        if self._try_unwind_exception_names_in_zero_cost_context(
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
        ) is not None:
            return True
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        normalized_context = self._normalized_clean_callable_context(
            current_func,
            clean_callable_names=clean_context["clean_callable_names"]
            if clean_callable_names is None
            else clean_callable_names,
            clean_callable_list_names=clean_context["clean_callable_list_names"]
            if clean_callable_list_names is None
            else clean_callable_list_names,
            clean_callable_dict_names=clean_context["clean_callable_dict_names"]
            if clean_callable_dict_names is None
            else clean_callable_dict_names,
            clean_callable_set_names=clean_context["clean_callable_set_names"]
            if clean_callable_set_names is None
            else clean_callable_set_names,
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"]
            if clean_callable_tuple_names is None
            else clean_callable_tuple_names,
            clean_callable_array_names=clean_context["clean_callable_array_names"]
            if clean_callable_array_names is None
            else clean_callable_array_names,
            clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"]
            if clean_callable_list_iterator_names is None
            else clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"]
            if clean_callable_set_iterator_names is None
            else clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"]
            if clean_callable_tuple_iterator_names is None
            else clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"]
            if clean_callable_array_iterator_names is None
            else clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"]
            if clean_callable_dict_view_iterator_names is None
            else clean_callable_dict_view_iterator_names,
        )
        clean_callable_names = normalized_context["clean_callable_names"]
        clean_callable_list_names = normalized_context["clean_callable_list_names"]
        clean_callable_dict_names = normalized_context["clean_callable_dict_names"]
        clean_callable_set_names = normalized_context["clean_callable_set_names"]
        clean_callable_tuple_names = normalized_context["clean_callable_tuple_names"]
        clean_callable_array_names = normalized_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = normalized_context["clean_callable_list_iterator_names"]
        clean_callable_set_iterator_names = normalized_context["clean_callable_set_iterator_names"]
        clean_callable_tuple_iterator_names = normalized_context["clean_callable_tuple_iterator_names"]
        clean_callable_array_iterator_names = normalized_context["clean_callable_array_iterator_names"]
        clean_callable_dict_view_iterator_names = normalized_context["clean_callable_dict_view_iterator_names"]
        return self._try_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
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
