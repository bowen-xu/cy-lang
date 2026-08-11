"""判断 try/except 在 zero-cost 上下文中是否可能向外传播异常。"""

from __future__ import annotations

from cyc.hir.nodes import (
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
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState
from cyc.mir.exception_unwind_host import ExceptionUnwindHost

__all__: list[str] = ["ExceptionTryExceptUnwindAnalysisMixin"]


class ExceptionTryExceptUnwindAnalysisMixin:
    """判断 try/except 主体与 catch body 是否可能向外 unwind。"""

    def _try_except_may_unwind_in_zero_cost_context(
        self: ExceptionUnwindHost,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool:
        if stmt.finally_body:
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
        clean_callable_list_iterator_names = set(
            clean_context["clean_callable_list_iterator_names"]
        )
        clean_callable_set_iterator_names = set(
            clean_context["clean_callable_set_iterator_names"]
        )
        clean_callable_tuple_iterator_names = set(
            clean_context["clean_callable_tuple_iterator_names"]
        )
        clean_callable_array_iterator_names = set(
            clean_context["clean_callable_array_iterator_names"]
        )
        clean_callable_dict_view_iterator_names = set(
            clean_context["clean_callable_dict_view_iterator_names"]
        )
        legacy_callable_boundary_names = set(
            clean_context.get("legacy_callable_boundary_names", set())
        )
        for nested in self._walk_try_body_statements_skipping_caught_nested_try(
            stmt.body,
            stmt.except_clauses,
            current_func,
            visiting,
        ):
            if nested is stmt:
                continue
            if isinstance(nested, HirRaise):
                if not self._raise_supports_zero_cost_fast_path(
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
                ) or not self._raise_is_caught_by_except_clauses(
                    nested, stmt.except_clauses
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
            if isinstance(
                nested,
                HirVarDecl,
            ) and not self._local_var_decl_supports_zero_cost_fast_path(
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
                and not self._stmt_calls_only_zero_cost_no_unwind_functions(
                    nested, visiting
                )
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
            catch_clean_callable_list_names = set(
                clean_context["clean_callable_list_names"]
            )
            catch_clean_callable_dict_names = set(
                clean_context["clean_callable_dict_names"]
            )
            catch_clean_callable_set_names = set(
                clean_context["clean_callable_set_names"]
            )
            catch_clean_callable_tuple_names = set(
                clean_context["clean_callable_tuple_names"]
            )
            catch_clean_callable_list_iterator_names = set(
                clean_context["clean_callable_list_iterator_names"]
            )
            catch_clean_callable_set_iterator_names = set(
                clean_context["clean_callable_set_iterator_names"]
            )
            catch_clean_callable_tuple_iterator_names = set(
                clean_context["clean_callable_tuple_iterator_names"]
            )
            catch_clean_callable_dict_view_iterator_names = set(
                clean_context["clean_callable_dict_view_iterator_names"]
            )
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
                if isinstance(
                    nested, (HirBreak, HirContinue, HirFor, HirWhile, HirFunction)
                ):
                    return True
                if isinstance(
                    nested, HirVarDecl
                ) and not self._var_decl_supports_zero_cost_fast_path(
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
                    clean_callable_dict_view_iterator_names=(
                        catch_clean_callable_dict_view_iterator_names
                    ),
                    legacy_callable_boundary_names=clean_context[
                        "legacy_callable_boundary_names"
                    ],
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
                    clean_callable_dict_view_iterator_names=(
                        catch_clean_callable_dict_view_iterator_names
                    ),
                    legacy_callable_boundary_names=clean_context[
                        "legacy_callable_boundary_names"
                    ],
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
                    clean_callable_dict_view_iterator_names=(
                        catch_clean_callable_dict_view_iterator_names
                    ),
                    legacy_callable_boundary_names=clean_context[
                        "legacy_callable_boundary_names"
                    ],
                ):
                    return True
                if self._stmt_contains_call_expr(
                    nested
                ) and not self._stmt_calls_only_zero_cost_no_unwind_functions(
                    nested, visiting
                ):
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
                    clean_callable_dict_view_iterator_names=(
                        catch_clean_callable_dict_view_iterator_names
                    ),
                )
        return False
