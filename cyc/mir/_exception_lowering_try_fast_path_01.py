"""Exception lowering 的 try_fast_path 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAssign,
    HirFor,
    HirFunction,
    HirStatement,
    HirTry,
    HirVarDecl,
)
from cyc.mir.exception_contract import TryCallableContext

class _ExceptionLoweringTryFastPath01:
    """封装 try_fast_path 相关的 zero-cost EH 行为。"""

    def _lower_try(self, stmt: HirTry):
        self._preallocate_variant_union_locals(stmt)
        current_func = getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        if self._try_except_finally_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
            clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
            clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
        ):
            self._lower_try(self._desugar_try_except_finally(stmt))
            return
        if self._try_finally_supports_zero_cost_normal_only(stmt):
            self._lower_zero_cost_finally_normal_only(stmt)
            return
        if self._try_finally_supports_zero_cost_return_cleanup(
            stmt,
            current_func=current_func,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
            clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"],
            clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
            clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
        ):
            self._lower_zero_cost_finally_return_cleanup(stmt)
            return
        if self._try_finally_supports_zero_cost_loop_exit_cleanup(
            stmt,
            current_func=current_func,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
            clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"],
            clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
            clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
        ):
            if self._try_body_contains_call(stmt):
                self._lower_zero_cost_finally_control_flow_cleanup_with_unwind_region(
                    stmt,
                    region_name="zero_finally_loop_exit",
                )
            else:
                self._lower_zero_cost_finally_control_flow_cleanup(stmt)
            return
        if self._try_finally_supports_zero_cost_unwind_cleanup(stmt):
            self._lower_zero_cost_finally_unwind_cleanup(stmt)
            return
        if self._try_supports_zero_cost_fast_path(stmt, current_func=current_func, **clean_context):
            self._lower_zero_cost_try(stmt)
            return
        raise NotImplementedError(
            "unsupported zero-cost try/except/finally shape; "
            "legacy explicit-state try lowering is retired"
        )

    def _update_try_callable_context_for_stmt(
        self,
        stmt: HirStatement,
        context: TryCallableContext,
        current_func: HirFunction | None,
    ) -> None:
        """按线性执行语义更新 try 前路径的 callable storage 证明。"""

        if isinstance(stmt, HirFor):
            self._update_try_callable_loop_context(stmt, context)
            return
        if isinstance(stmt, HirVarDecl):
            self._update_try_callable_decl_context(stmt, context)
            return
        if isinstance(stmt, HirAssign):
            self._update_try_callable_assignment_context(stmt, context, current_func)

    def _update_try_callable_loop_context(
        self,
        stmt: HirFor,
        context: TryCallableContext,
    ) -> None:
        """将 for target 已证明的 storage 形态加入当前路径。"""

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
        clean_callable_names.update(
            self._clean_callable_targets_from_list_loop(
                stmt,
                clean_callable_list_names,
                clean_callable_tuple_names,
                clean_callable_dict_names,
            )
        )
        clean_callable_dict_names.update(
            self._clean_callable_dict_targets_from_list_loop(
                stmt,
                clean_callable_list_names,
                clean_callable_tuple_names,
                clean_callable_dict_names,
            )
        )
        clean_callable_names.update(
            self._clean_callable_targets_from_dict_view_loop(stmt, clean_callable_dict_names)
        )
        clean_callable_list_names.update(
            self._clean_callable_list_targets_from_dict_view_loop(stmt, clean_callable_dict_names)
        )
        clean_callable_dict_names.update(
            self._clean_callable_dict_targets_from_dict_view_loop(stmt, clean_callable_dict_names)
        )
        clean_callable_tuple_names.update(
            self._clean_callable_tuple_targets_from_dict_items_loop(stmt, clean_callable_dict_names)
        )
        clean_callable_names.update(
            self._clean_callable_targets_from_set_loop(stmt, clean_callable_set_names)
        )
        clean_callable_names.update(
            self._clean_callable_targets_from_set_iterator_loop(
                stmt,
                clean_callable_set_iterator_names,
            )
        )
        clean_callable_names.update(
            self._clean_callable_targets_from_tuple_loop(stmt, clean_callable_tuple_names)
        )
        clean_callable_names.update(
            self._clean_callable_targets_from_array_loop(stmt, clean_callable_array_names)
        )
        clean_callable_names.update(
            self._clean_callable_targets_from_list_iterator_loop(
                stmt,
                clean_callable_list_iterator_names,
            )
        )
        clean_callable_list_names.update(
            self._clean_callable_list_targets_from_list_iterator_loop(
                stmt,
                clean_callable_list_iterator_names,
            )
        )
        clean_callable_dict_names.update(
            self._clean_callable_dict_targets_from_list_iterator_loop(
                stmt,
                clean_callable_list_iterator_names,
            )
        )
        clean_callable_names.update(
            self._clean_callable_targets_from_tuple_iterator_loop(
                stmt,
                clean_callable_tuple_names,
                clean_callable_tuple_iterator_names,
            )
        )
        clean_callable_names.update(
            self._clean_callable_targets_from_array_iterator_loop(
                stmt,
                clean_callable_array_names,
                clean_callable_array_iterator_names,
            )
        )
        clean_callable_names.update(
            self._clean_callable_targets_from_dict_view_iterator_loop(
                stmt,
                clean_callable_dict_names,
                clean_callable_dict_view_iterator_names,
            )
        )
        clean_callable_list_names.update(
            self._clean_callable_list_targets_from_dict_view_iterator_loop(
                stmt,
                clean_callable_dict_names,
                clean_callable_dict_view_iterator_names,
            )
        )
        clean_callable_dict_names.update(
            self._clean_callable_dict_targets_from_dict_view_iterator_loop(
                stmt,
                clean_callable_dict_names,
                clean_callable_dict_view_iterator_names,
            )
        )
        clean_callable_tuple_names.update(
            self._clean_callable_tuple_targets_from_dict_items_iterator_loop(
                stmt,
                clean_callable_dict_names,
                clean_callable_dict_view_iterator_names,
            )
        )
