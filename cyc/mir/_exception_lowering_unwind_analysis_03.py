"""Exception lowering 的 unwind_analysis 职责分片 3。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirBreak,
    HirContinue,
    HirFor,
    HirFunction,
    HirRaise,
    HirReturn,
    HirTry,
    HirVarDecl,
    HirWhile,
)

class _ExceptionLoweringUnwindAnalysis03:
    """封装 unwind_analysis 相关的 zero-cost EH 行为。"""

    def _try_except_may_unwind_in_zero_cost_context(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        if getattr(stmt, "finally_body", None):
            return True
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        if not stmt.except_clauses or not self._try_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
            **clean_context,
        ):
            return True
        clean_callable_names = set(clean_context["clean_callable_names"])
        clean_callable_list_names = set(clean_context["clean_callable_list_names"])
        clean_callable_dict_names = set(clean_context["clean_callable_dict_names"])
        clean_callable_set_names = set(clean_context["clean_callable_set_names"])
        clean_callable_tuple_names = set(clean_context["clean_callable_tuple_names"])
        clean_callable_array_names = set(clean_context["clean_callable_array_names"])
        clean_callable_list_iterator_names = set(clean_context["clean_callable_list_iterator_names"])
        clean_callable_set_iterator_names = set(clean_context["clean_callable_set_iterator_names"])
        clean_callable_tuple_iterator_names = set(clean_context["clean_callable_tuple_iterator_names"])
        clean_callable_array_iterator_names = set(clean_context["clean_callable_array_iterator_names"])
        clean_callable_dict_view_iterator_names = set(clean_context["clean_callable_dict_view_iterator_names"])
        legacy_callable_boundary_names = set(clean_context.get("legacy_callable_boundary_names", set()))
        for nested in self._walk_try_body_statements_skipping_caught_nested_try(
            stmt.body,
            stmt.except_clauses,
            current_func,
            visiting,
        ):
            if nested is stmt:
                continue
            if isinstance(nested, HirRaise):
                if (
                    not self._raise_supports_zero_cost_fast_path(
                        nested,
                        visiting=visiting,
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
                    )
                    or not self._raise_is_caught_by_except_clauses(nested, stmt.except_clauses)
                ):
                    return True
                continue
            if isinstance(nested, HirReturn):
                continue
            if isinstance(nested, HirTry):
                if not self._nested_try_unwinds_are_caught_by_except_clauses(
                    nested,
                    stmt.except_clauses,
                    current_func,
                    visiting,
                ):
                    return True
                continue
            if isinstance(nested, (HirBreak, HirContinue)):
                continue
            if isinstance(nested, (HirFor, HirWhile, HirFunction)):
                return True
            if isinstance(nested, HirVarDecl):
                if not self._local_var_decl_supports_zero_cost_fast_path(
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
                    return True
            if self._statement_dynamic_call_effect_summary(
                nested,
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
                return True
            if self._stmt_calls_explicit_exception_abi_function(
                nested,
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
            ) and not self._stmt_call_unwinds_are_caught_by_except_clauses(
                nested,
                stmt.except_clauses,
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
            ):
                return True
            if (
                self._stmt_contains_call_expr(nested)
                and not self._stmt_calls_only_zero_cost_no_unwind_functions(nested, visiting)
                and not self._stmt_call_unwinds_are_caught_by_except_clauses(
                    nested,
                    stmt.except_clauses,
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
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                )
            ):
                return True
            self._update_clean_callable_context_from_stmt(
                nested,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
        for _, _, except_body in stmt.except_clauses:
            catch_clean_callable_names = set(clean_context["clean_callable_names"])
            catch_clean_callable_list_names = set(clean_context["clean_callable_list_names"])
            catch_clean_callable_dict_names = set(clean_context["clean_callable_dict_names"])
            catch_clean_callable_set_names = set(clean_context["clean_callable_set_names"])
            catch_clean_callable_tuple_names = set(clean_context["clean_callable_tuple_names"])
            catch_clean_callable_list_iterator_names = set(clean_context["clean_callable_list_iterator_names"])
            catch_clean_callable_set_iterator_names = set(clean_context["clean_callable_set_iterator_names"])
            catch_clean_callable_tuple_iterator_names = set(clean_context["clean_callable_tuple_iterator_names"])
            catch_clean_callable_dict_view_iterator_names = set(clean_context["clean_callable_dict_view_iterator_names"])
            for nested in self._walk_statements_skipping_supported_nested_try(
                except_body,
                current_func=current_func,
                visiting=visiting,
            ):
                if isinstance(nested, HirReturn):
                    continue
                if isinstance(nested, HirRaise):
                    return True
                if isinstance(nested, HirTry):
                    if not self._nested_try_does_not_unwind_in_zero_cost_context(
                        nested,
                        current_func,
                        visiting,
                    ):
                        return True
                    continue
                if isinstance(nested, (HirBreak, HirContinue, HirFor, HirWhile, HirFunction)):
                    return True
                if isinstance(nested, HirVarDecl) and not self._var_decl_supports_zero_cost_fast_path(
                    nested,
                    current_func,
                    clean_callable_names=catch_clean_callable_names,
                    clean_callable_list_names=catch_clean_callable_list_names,
                    clean_callable_dict_names=catch_clean_callable_dict_names,
                    clean_callable_set_names=catch_clean_callable_set_names,
                    clean_callable_tuple_names=catch_clean_callable_tuple_names,
                    clean_callable_list_iterator_names=catch_clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=catch_clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=catch_clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=catch_clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
                ):
                    return True
                if self._statement_dynamic_call_effect_summary(
                    nested,
                    clean_callable_names=catch_clean_callable_names,
                    clean_callable_list_names=catch_clean_callable_list_names,
                    clean_callable_dict_names=catch_clean_callable_dict_names,
                    clean_callable_set_names=catch_clean_callable_set_names,
                    clean_callable_tuple_names=catch_clean_callable_tuple_names,
                    clean_callable_list_iterator_names=catch_clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=catch_clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=catch_clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=catch_clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
                    allow_clean_vref_dispatch=True,
                ).dynamic_call_boundary:
                    return True
                if self._stmt_calls_explicit_exception_abi_function(
                    nested,
                    current_func,
                    clean_callable_names=catch_clean_callable_names,
                    clean_callable_list_names=catch_clean_callable_list_names,
                    clean_callable_dict_names=catch_clean_callable_dict_names,
                    clean_callable_set_names=catch_clean_callable_set_names,
                    clean_callable_tuple_names=catch_clean_callable_tuple_names,
                    clean_callable_list_iterator_names=catch_clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=catch_clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=catch_clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=catch_clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
                ):
                    return True
                if self._stmt_contains_call_expr(nested) and not self._stmt_calls_only_zero_cost_no_unwind_functions(nested, visiting):
                    return True
                self._update_clean_callable_context_from_stmt(
                    nested,
                    catch_clean_callable_names,
                    clean_callable_list_names=catch_clean_callable_list_names,
                    clean_callable_dict_names=catch_clean_callable_dict_names,
                    clean_callable_set_names=catch_clean_callable_set_names,
                    clean_callable_tuple_names=catch_clean_callable_tuple_names,
                    clean_callable_list_iterator_names=catch_clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=catch_clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=catch_clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=catch_clean_callable_dict_view_iterator_names,
                )
        return False
