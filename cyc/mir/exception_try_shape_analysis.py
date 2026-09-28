"""判定 try/except 结构能否进入 zero-cost EH 快路径。"""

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

__all__: list[str] = ["ExceptionTryShapeAnalysisMixin"]


class ExceptionTryShapeAnalysisMixin:
    """编排 try/except 快路径的 shape 与 effect 判定。"""

    def _try_supports_zero_cost_fast_path(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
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
        current_func = current_func or self._current_hir_func
        if visiting is None:
            visiting = set()
        requested_clean_context = {
            "clean_callable_names": clean_callable_names,
            "clean_callable_list_names": clean_callable_list_names,
            "clean_callable_dict_names": clean_callable_dict_names,
            "clean_callable_set_names": clean_callable_set_names,
            "clean_callable_tuple_names": clean_callable_tuple_names,
            "clean_callable_array_names": clean_callable_array_names,
            "clean_callable_list_iterator_names": clean_callable_list_iterator_names,
            "clean_callable_set_iterator_names": clean_callable_set_iterator_names,
            "clean_callable_tuple_iterator_names": clean_callable_tuple_iterator_names,
            "clean_callable_array_iterator_names": clean_callable_array_iterator_names,
            "clean_callable_dict_view_iterator_names": clean_callable_dict_view_iterator_names,
        }
        requested_context = {
            **requested_clean_context,
            "legacy_callable_boundary_names": legacy_callable_boundary_names,
        }

        # 第一步：优先识别带 finally/return 的专用 lowering 形态。
        if self._try_supports_zero_cost_special_form(
            stmt,
            current_func=current_func,
            visiting=visiting,
            requested_context=requested_context,
        ):
            return True
        if not stmt.except_clauses or stmt.finally_body:
            return False
        if current_func is None:
            return False
        context = self._new_try_callable_context(
            current_func,
            requested_clean_context,
            legacy_callable_boundary_names,
        )
        base_context = context.copy()
        clean_callable_names = context.clean_callable_names
        clean_callable_list_names = context.clean_callable_list_names
        clean_callable_dict_names = context.clean_callable_dict_names
        clean_callable_set_names = context.clean_callable_set_names
        clean_callable_tuple_names = context.clean_callable_tuple_names
        clean_callable_array_names = context.clean_callable_array_names
        clean_callable_list_iterator_names = context.clean_callable_list_iterator_names
        clean_callable_set_iterator_names = context.clean_callable_set_iterator_names
        clean_callable_tuple_iterator_names = (
            context.clean_callable_tuple_iterator_names
        )
        clean_callable_array_iterator_names = (
            context.clean_callable_array_iterator_names
        )
        clean_callable_dict_view_iterator_names = (
            context.clean_callable_dict_view_iterator_names
        )
        legacy_callable_boundary_names = context.legacy_callable_boundary_names
        thrown_names = self._try_body_thrown_names(
            stmt,
            current_func=current_func,
            visiting=visiting,
            context=context,
        )
        # 未知 thrown type 仍可使用 zero-cost EH：runtime landing pad 会按
        # 实际 type id 匹配 handler，并把未匹配异常继续 resume。它只影响
        # 静态 payload narrowing，不能被误判为 dynamic ABI 不兼容。
        for nested in self._walk_try_body_statements_skipping_zero_cost_nested_try(
            stmt.body,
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
                    return False
                continue
            if isinstance(nested, (HirBreak, HirContinue)):
                continue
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
                return False
            if isinstance(
                nested, HirDel
            ) and not self._del_stmt_supports_zero_cost_fast_path(nested):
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
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            self._update_legacy_callable_boundary_context_from_stmt(
                nested, legacy_callable_boundary_names
            )
        return self._catch_clauses_support_zero_cost_fast_path(
            stmt,
            base_context=base_context,
            thrown_names=thrown_names,
            current_func=current_func,
            visiting=visiting,
        )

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

    def _try_supports_zero_cost_special_form(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        *,
        current_func: HirFunction | None,
        visiting: set[int],
        requested_context: dict[str, set[str] | None],
    ) -> bool:
        """判断 finally/return 专用 lowering 是否已经覆盖当前 try。"""

        if self._try_except_finally_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
            **requested_context,
        ):
            return True
        if self._try_finally_supports_zero_cost_normal_only(
            stmt, current_func=current_func, visiting=visiting
        ):
            return True
        if self._try_finally_supports_zero_cost_return_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
            **requested_context,
        ):
            return True
        if self._try_finally_supports_zero_cost_loop_exit_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
            **requested_context,
        ):
            return True
        if self._try_finally_supports_zero_cost_unwind_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
        ):
            return True
        if current_func is not None and not self._uses_zero_cost_exceptions(
            current_func
        ):
            return False
        return self._try_except_return_control_flow_supports_zero_cost(
            stmt,
            current_func=current_func,
            visiting=visiting,
            **requested_context,
        )

    def _new_try_callable_context(
        self: ExceptionFinallyHost,
        current_func: HirFunction,
        requested_clean_context: dict[str, set[str] | None],
        legacy_callable_boundary_names: set[str] | None,
    ) -> TryCallableContext:
        """从当前函数建立独立的 try 路径 callable 证明状态。"""

        clean_context = self._normalized_clean_callable_context(
            current_func,
            **requested_clean_context,
        )
        return TryCallableContext.from_normalized_context(
            clean_context,
            legacy_callable_boundary_names,
        )
