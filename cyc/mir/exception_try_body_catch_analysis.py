"""分析 try body 与 catch body 的 zero-cost EH fast-path 条件。"""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.exception_effects import CleanupEffect
from cyc.hir.nodes import (
    HirBreak,
    HirContinue,
    HirDel,
    HirFunction,
    HirRaise,
    HirReturn,
    HirTry,
    HirVarDecl,
)
from cyc.mir.exception_contract import TryCallableContext
from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionTryBodyCatchAnalysisMixin"]


class ExceptionTryBodyCatchAnalysisMixin:
    """封装 try/catch body 的递归 fast-path 判定。"""

    def _try_body_supports_zero_cost_fast_path(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        *,
        current_func: HirFunction,
        visiting: set[int],
        context: TryCallableContext,
    ) -> bool:
        """验证 try body 的 nested statement、cleanup 和 callable 边界。"""

        support_kwargs = context.as_mutable_support_kwargs()
        clean_callable_names = context.clean_callable_names
        clean_callable_list_names = context.clean_callable_list_names
        clean_callable_dict_names = context.clean_callable_dict_names
        clean_callable_set_names = context.clean_callable_set_names
        clean_callable_tuple_names = context.clean_callable_tuple_names
        clean_callable_list_iterator_names = context.clean_callable_list_iterator_names
        clean_callable_set_iterator_names = context.clean_callable_set_iterator_names
        clean_callable_tuple_iterator_names = (
            context.clean_callable_tuple_iterator_names
        )
        clean_callable_dict_view_iterator_names = (
            context.clean_callable_dict_view_iterator_names
        )
        legacy_callable_boundary_names = context.legacy_callable_boundary_names
        # 未知 thrown type 仍可使用 zero-cost EH：runtime landing pad 会按实际 type id 匹配
        # handler，并把未匹配异常继续 resume。它只影响静态 payload narrowing。
        for nested in self._walk_try_body_statements_skipping_zero_cost_nested_try(
            stmt.body,
            current_func,
            visiting,
            **support_kwargs,
        ):
            if nested is stmt:
                continue
            if isinstance(nested, HirRaise):
                if not self._raise_supports_zero_cost_fast_path(
                    nested,
                    visiting=visiting,
                    current_func=current_func,
                    **support_kwargs,
                ):
                    return False
                continue
            if isinstance(nested, HirReturn):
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
                    return False
                continue
            if isinstance(nested, HirTry):
                if not self._nested_try_can_be_lowered_in_zero_cost_try_body(
                    nested,
                    current_func,
                    visiting,
                    **support_kwargs,
                ):
                    return False
                continue
            if isinstance(nested, (HirBreak, HirContinue)):
                continue
            if isinstance(nested, HirVarDecl) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
                current_func,
                **support_kwargs,
            ):
                return False
            if isinstance(nested, HirDel) and not self._del_stmt_supports_zero_cost_fast_path(
                nested
            ):
                return False
            nested_effect = self._statement_cleanup_effect_summary(
                nested,
                current_func,
                visiting,
            )
            if CleanupEffect.TEMPORARY in nested_effect.cleanup_effects:
                return False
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
                return False
            self._update_clean_callable_context_from_stmt(
                nested,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            self._update_legacy_callable_boundary_context_from_stmt(
                nested, support_kwargs["legacy_callable_boundary_names"]
            )
        return True

    def _try_body_thrown_names(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        *,
        current_func: HirFunction,
        visiting: set[int],
        context: TryCallableContext,
    ) -> set[str] | None:
        """汇总 try body 的静态 thrown type，并推进 callable 证明状态。"""

        body_effect = self._zero_cost_try_body_effect_summary(
            stmt,
            current_func,
            visiting,
            **context.as_mutable_support_kwargs(),
        )
        return self._legacy_thrown_names_from_summary(body_effect)

    def _catch_clauses_support_zero_cost_fast_path(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        *,
        base_context: TryCallableContext,
        thrown_names: set[str] | None,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        """逐个验证 catch binding、payload view 和 body cleanup。"""

        for caught_name, as_name, body in stmt.except_clauses:
            if (
                caught_name not in BUILTIN_EXCEPTIONS
                and caught_name not in self._class_fields
            ):
                return False
            if self._zero_cost_catch_binding_needs_dynamic_payload(
                caught_name, as_name, body, thrown_names
            ):
                return False
            record_view_aliases: set[str] = (
                self._except_binding_record_view_alias_info(
                    as_name,
                    body,
                    payload_field_allowed=self._zero_cost_payload_field_allowed_for_catch_binding(
                        caught_name,
                        as_name,
                        body,
                        thrown_names,
                    ),
                    direct_alias_payload_field_allowed=True,
                )[0]
                if as_name
                else set()
            )
            catch_context = base_context.copy()
            if not self._zero_cost_catch_body_supports_fast_path(
                body,
                caught_name=caught_name,
                as_name=as_name,
                thrown_names=thrown_names,
                record_view_aliases=record_view_aliases,
                current_func=current_func,
                visiting=visiting,
                **catch_context.as_mutable_support_kwargs(),
            ):
                return False
        return True
