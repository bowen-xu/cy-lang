"""Function zero-cost statement analysis."""

from __future__ import annotations

from dataclasses import dataclass

__all__: list[str] = [
    "FunctionZeroCostStatementMixin",
    "FunctionZeroCostStatementOrchestrator",
]

from cyc.hir.nodes import (
    HirAssign,
    HirFor,
    HirFunction,
    HirFuncType,
    HirMatchCase,
    HirStatement,
    HirVarDecl,
)
from cyc.mir.function_host import FunctionLoweringHost


@dataclass(slots=True)
class FunctionZeroCostStatementOrchestrator:
    """Own function statement-level zero-cost context propagation and proving."""

    host: FunctionLoweringHost

    def update_zero_cost_support_context_from_match_case(
        self,
        case: HirMatchCase,
        clean_context: dict[str, set[str]],
    ) -> None:
        """Update the clean callable context based on match binding."""

        host = self.host
        bind_name = (case).bind_name
        if not bind_name:
            return
        bind_decl = (case).bind_decl
        bind_type = host._canonical_type(
            bind_decl.resolved_type if bind_decl is not None else case.pattern_type
        )
        if isinstance(bind_type, HirFuncType):
            clean_context["callable"].add(bind_name)
            return
        if host._type_is_top_level_callable_list(bind_type):
            clean_context["callable_list"].add(bind_name)
            return
        if host._type_is_top_level_callable_dict_value(bind_type):
            clean_context["callable_dict"].add(bind_name)
            return
        if host._type_is_top_level_callable_set(bind_type):
            clean_context["callable_set"].add(bind_name)
            return
        if host._type_is_top_level_callable_tuple(bind_type):
            clean_context["callable_tuple"].add(bind_name)

    def function_stmt_expressions_support_zero_cost_fast_path(
        self,
        stmt: HirStatement,
        func: HirFunction,
        clean_context: dict[str, set[str]],
    ) -> bool:
        """Determine whether a statement expression satisfies the zero-cost fast path."""

        host = self.host
        if host._statement_dynamic_call_effect_summary(
            stmt,
            current_func=func,
            clean_callable_names=clean_context["callable"],
            clean_callable_list_names=clean_context["callable_list"],
            clean_callable_dict_names=clean_context["callable_dict"],
            clean_callable_set_names=clean_context["callable_set"],
            clean_callable_tuple_names=clean_context["callable_tuple"],
            clean_callable_array_names=clean_context["callable_array"],
            clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
            clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
            clean_callable_tuple_iterator_names=clean_context[
                "callable_tuple_iterator"
            ],
            clean_callable_array_iterator_names=clean_context[
                "callable_array_iterator"
            ],
            clean_callable_dict_view_iterator_names=clean_context[
                "callable_dict_view_iterator"
            ],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary"],
            allow_clean_vref_dispatch=True,
        ).dynamic_call_boundary:
            return False
        return not host._stmt_calls_explicit_exception_abi_function(
            stmt,
            func,
            clean_callable_names=clean_context["callable"],
            clean_callable_list_names=clean_context["callable_list"],
            clean_callable_dict_names=clean_context["callable_dict"],
            clean_callable_set_names=clean_context["callable_set"],
            clean_callable_tuple_names=clean_context["callable_tuple"],
            clean_callable_array_names=clean_context["callable_array"],
            clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
            clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
            clean_callable_tuple_iterator_names=clean_context[
                "callable_tuple_iterator"
            ],
            clean_callable_array_iterator_names=clean_context[
                "callable_array_iterator"
            ],
            clean_callable_dict_view_iterator_names=clean_context[
                "callable_dict_view_iterator"
            ],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary"],
        )

    def update_zero_cost_support_context_from_for_targets(
        self,
        stmt: HirFor,
        clean_context: dict[str, set[str]],
    ) -> None:
        """Propagate the clean callable context based on the for-loop target."""

        host = self.host
        clean_context["callable"].update(
            host._clean_callable_targets_from_dict_view_loop(
                stmt, clean_context["callable_dict"]
            )
        )
        clean_context["callable_list"].update(
            host._clean_callable_list_targets_from_dict_view_loop(
                stmt, clean_context["callable_dict"]
            )
        )
        clean_context["callable_dict"].update(
            host._clean_callable_dict_targets_from_dict_view_loop(
                stmt, clean_context["callable_dict"]
            )
        )
        clean_context["callable_list"].update(
            host._clean_callable_list_targets_from_list_loop(
                stmt,
                clean_context["callable_list"],
                clean_context["callable_tuple"],
                clean_context["callable_dict"],
            )
        )
        clean_context["callable_dict"].update(
            host._clean_callable_dict_targets_from_list_loop(
                stmt,
                clean_context["callable_list"],
                clean_context["callable_tuple"],
                clean_context["callable_dict"],
            )
        )
        clean_context["callable_tuple"].update(
            host._clean_callable_tuple_targets_from_dict_items_loop(
                stmt, clean_context["callable_dict"]
            )
        )
        clean_context["callable"].update(
            host._clean_callable_targets_from_set_loop(
                stmt, clean_context["callable_set"]
            )
        )
        clean_context["callable"].update(
            host._clean_callable_targets_from_set_iterator_loop(
                stmt, clean_context["callable_set_iterator"]
            )
        )
        clean_context["callable"].update(
            host._clean_callable_targets_from_tuple_loop(
                stmt, clean_context["callable_tuple"]
            )
        )
        clean_context["callable"].update(
            host._clean_callable_targets_from_array_loop(
                stmt, clean_context["callable_array"]
            )
        )
        clean_context["callable"].update(
            host._clean_callable_targets_from_list_iterator_loop(
                stmt, clean_context["callable_list_iterator"]
            )
        )
        clean_context["callable_list"].update(
            host._clean_callable_list_targets_from_list_iterator_loop(
                stmt,
                clean_context["callable_list_iterator"],
            )
        )
        clean_context["callable_dict"].update(
            host._clean_callable_dict_targets_from_list_iterator_loop(
                stmt,
                clean_context["callable_list_iterator"],
            )
        )
        clean_context["callable"].update(
            host._clean_callable_targets_from_tuple_iterator_loop(
                stmt,
                clean_context["callable_tuple"],
                clean_context["callable_tuple_iterator"],
            )
        )
        clean_context["callable"].update(
            host._clean_callable_targets_from_array_iterator_loop(
                stmt,
                clean_context["callable_array"],
                clean_context["callable_array_iterator"],
            )
        )
        clean_context["callable"].update(
            host._clean_callable_targets_from_dict_view_iterator_loop(
                stmt,
                clean_context["callable_dict"],
                clean_context["callable_dict_view_iterator"],
            )
        )
        clean_context["callable_list"].update(
            host._clean_callable_list_targets_from_dict_view_iterator_loop(
                stmt,
                clean_context["callable_dict"],
                clean_context["callable_dict_view_iterator"],
            )
        )
        clean_context["callable_dict"].update(
            host._clean_callable_dict_targets_from_dict_view_iterator_loop(
                stmt,
                clean_context["callable_dict"],
                clean_context["callable_dict_view_iterator"],
            )
        )
        clean_context["callable_tuple"].update(
            host._clean_callable_tuple_targets_from_dict_items_iterator_loop(
                stmt,
                clean_context["callable_dict"],
                clean_context["callable_dict_view_iterator"],
            )
        )

    def update_zero_cost_support_context_from_linear_stmt(
        self,
        stmt: HirStatement,
        func: HirFunction,
        clean_context: dict[str, set[str]],
    ) -> None:
        """Update the clean callable context based on linear statements."""

        host = self.host
        if isinstance(stmt, HirFor):
            self.update_zero_cost_support_context_from_for_targets(stmt, clean_context)
        if isinstance(stmt, HirVarDecl):
            host._update_zero_cost_support_context_from_var_decl(
                stmt, func, clean_context
            )
        if isinstance(stmt, HirAssign):
            host._update_zero_cost_support_context_from_assign(stmt, clean_context)
        host._update_clean_callable_context_from_stmt(
            stmt,
            clean_context["callable"],
            clean_callable_list_names=clean_context["callable_list"],
            clean_callable_dict_names=clean_context["callable_dict"],
            clean_callable_set_names=clean_context["callable_set"],
            clean_callable_tuple_names=clean_context["callable_tuple"],
            clean_callable_array_names=clean_context["callable_array"],
            clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
            clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
            clean_callable_tuple_iterator_names=clean_context[
                "callable_tuple_iterator"
            ],
            clean_callable_array_iterator_names=clean_context[
                "callable_array_iterator"
            ],
            clean_callable_dict_view_iterator_names=clean_context[
                "callable_dict_view_iterator"
            ],
        )


class FunctionZeroCostStatementMixin:
    """Compatibility facade delegating to the statement-level zero-cost collaborator."""

    def _update_zero_cost_support_context_from_match_case(
        self: FunctionLoweringHost,
        case: HirMatchCase,
        clean_context: dict[str, set[str]],
    ) -> None:
        FunctionZeroCostStatementOrchestrator(
            self
        ).update_zero_cost_support_context_from_match_case(case, clean_context)

    def _function_stmt_expressions_support_zero_cost_fast_path(
        self: FunctionLoweringHost,
        stmt: HirStatement,
        func: HirFunction,
        clean_context: dict[str, set[str]],
    ) -> bool:
        return FunctionZeroCostStatementOrchestrator(
            self
        ).function_stmt_expressions_support_zero_cost_fast_path(
            stmt,
            func,
            clean_context,
        )

    def _update_zero_cost_support_context_from_for_targets(
        self: FunctionLoweringHost,
        stmt: HirFor,
        clean_context: dict[str, set[str]],
    ) -> None:
        FunctionZeroCostStatementOrchestrator(
            self
        ).update_zero_cost_support_context_from_for_targets(stmt, clean_context)

    def _update_zero_cost_support_context_from_linear_stmt(
        self: FunctionLoweringHost,
        stmt: HirStatement,
        func: HirFunction,
        clean_context: dict[str, set[str]],
    ) -> None:
        FunctionZeroCostStatementOrchestrator(
            self
        ).update_zero_cost_support_context_from_linear_stmt(
            stmt,
            func,
            clean_context,
        )
