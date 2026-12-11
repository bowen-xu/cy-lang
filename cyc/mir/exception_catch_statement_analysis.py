"""Analyze zero-cost EH fast-path eligibility for a single catch-body statement."""

from __future__ import annotations

from cyc.hir.exception_effects import CleanupEffect, PayloadBorrowEffect
from cyc.hir.nodes import (
    HirBreak,
    HirContinue,
    HirDel,
    HirFunction,
    HirNameRef,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirVarDecl,
)
from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionCatchStatementAnalysisMixin"]


class ExceptionCatchStatementAnalysisMixin:
    """Evaluate a catch-body statement considering payload, cleanup, and call effects."""

    def _catch_stmt_payload_is_safe(
        self: ExceptionFinallyHost,
        nested: HirStatement,
        *,
        caught_name: str | None,
        as_name: str | None,
        record_view_aliases: set[str],
        body: list[HirStatement],
    ) -> bool:
        """Check whether a statement keeps borrowed catch payloads within the handler lifetime."""
        return not (
            self._stmt_mutates_user_exception_payload_ref(
                nested,
                caught_name,
                as_name,
                record_view_aliases,
                body,
            )
            or self._stmt_stores_user_exception_payload_ref_to_persistent_storage(
                nested,
                caught_name,
                as_name,
                record_view_aliases,
                body,
            )
            or self._stmt_passes_user_exception_payload_ref_to_call(
                nested,
                caught_name,
                as_name,
                record_view_aliases,
                body,
            )
        )

    def _zero_cost_catch_return_supports_fast_path(
        self: ExceptionFinallyHost,
        nested: HirReturn,
        *,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None,
        record_view_aliases: set[str],
        current_func: HirFunction | None,
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_set_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_array_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_array_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
        legacy_callable_boundary_names: set[str],
    ) -> bool:
        if caught_name is not None and as_name is not None:
            payload_effect = self._return_payload_borrow_effect_summary(
                nested,
                caught_name,
                as_name,
                record_view_aliases,
                body,
            )
            if PayloadBorrowEffect.ESCAPE in payload_effect.payload_borrow_effects:
                return False
        if self._statement_dynamic_call_effect_summary(
            nested,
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
            allow_clean_vref_dispatch=True,
        ).dynamic_call_boundary:
            return False
        if (
            current_func is not None
            and self._stmt_calls_explicit_exception_abi_function(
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
            )
        ):
            return False
        return self._zero_cost_catch_return_is_supported(
            caught_name,
            as_name,
            body,
            thrown_names,
        )

    def _zero_cost_catch_generic_stmt_supports_fast_path(
        self: ExceptionFinallyHost,
        nested: HirStatement,
        *,
        current_func: HirFunction | None,
        visiting: set[int],
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_set_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_array_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_array_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
        legacy_callable_boundary_names: set[str],
    ) -> bool:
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
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
            allow_clean_vref_dispatch=True,
        ).dynamic_call_boundary:
            return False
        return not (
            current_func is not None
            and self._stmt_calls_explicit_exception_abi_function(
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
            )
        )

    def _zero_cost_catch_stmt_supports_fast_path(
        self: ExceptionFinallyHost,
        nested: HirStatement,
        *,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None,
        record_view_aliases: set[str],
        current_func: HirFunction | None,
        visiting: set[int],
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_set_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_array_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_array_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        legacy_callable_boundary_names = legacy_callable_boundary_names or set()
        if not self._catch_stmt_payload_is_safe(
            nested,
            caught_name=caught_name,
            as_name=as_name,
            record_view_aliases=record_view_aliases,
            body=body,
        ):
            return False
        if isinstance(nested, HirRaise):
            if nested.expr is None:
                return True
            if self._is_exception_record_raise(nested):
                return True
            if (
                as_name
                and isinstance(nested.expr, HirNameRef)
                and nested.expr.name == as_name
            ):
                return True
            if (
                isinstance(nested.expr, HirNameRef)
                and nested.expr.name in record_view_aliases
            ):
                return True
            if self._is_user_exception_object_raise(nested):
                return True
            return self._zero_cost_catch_new_exception_raise_supported(
                nested,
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
        if isinstance(nested, HirReturn):
            return self._zero_cost_catch_return_supports_fast_path(
                nested,
                caught_name=caught_name,
                as_name=as_name,
                body=body,
                thrown_names=thrown_names,
                record_view_aliases=record_view_aliases,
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
        if isinstance(nested, HirTry):
            if current_func is None:
                return False
            return self._nested_try_does_not_unwind_in_zero_cost_context(
                nested,
                current_func,
                visiting,
            ) or self._nested_try_unwind_can_leave_zero_cost_catch_body(
                nested,
                current_func,
                visiting,
            )
        if isinstance(nested, (HirBreak, HirContinue)):
            # Control-flow lowering ends the active catch before break/continue leaves the handler;
            # they do not cross function boundaries or allow borrowed exception payloads to escape.
            return True
        if isinstance(
            nested,
            HirDel,
        ) and not self._del_stmt_supports_zero_cost_fast_path(nested):
            return False
        if isinstance(nested, HirVarDecl):
            record_view_names: set[str] = (
                {as_name, *record_view_aliases} if as_name else set()
            )
            if not (
                record_view_names
                and nested.initializer is not None
                and self._expr_is_exception_record_container_aggregate_literal(
                    nested.initializer,
                    record_view_names,
                )
            ) and not self._zero_cost_catch_var_decl_supports_fast_path(
                nested,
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
        return self._zero_cost_catch_generic_stmt_supports_fast_path(
            nested,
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

    def _zero_cost_catch_var_decl_supports_fast_path(
        self: ExceptionFinallyHost,
        stmt: HirVarDecl,
        *,
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_set_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_array_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_array_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        _ = legacy_callable_boundary_names
        typ = stmt.type_annotation or stmt.resolved_type
        if self._type_supports_zero_cost_fast_path(typ):
            return True
        if self._type_is_top_level_vref_tuple(typ) and (
            stmt.initializer is None
            or not self._expr_creates_cleanup_temporary(stmt.initializer)
        ):
            return True
        if self._type_is_top_level_vref_list(
            typ
        ) or self._type_is_top_level_vref_dict_value(typ):
            return True
        return (
            self._list_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_list_names,
                clean_callable_tuple_names,
            )
            or self._dict_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_list_names=clean_callable_list_names,
                clean_dict_names=clean_callable_dict_names,
                clean_tuple_names=clean_callable_tuple_names,
            )
            or self._set_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_set_names,
            )
            or self._tuple_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_tuple_names,
            )
            or self._array_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_array_names,
            )
            or self._list_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_list_names,
                clean_callable_list_iterator_names,
                clean_callable_dict_names,
                clean_callable_tuple_names,
            )
            or self._set_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_set_names,
                clean_callable_set_iterator_names,
            )
            or self._tuple_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_tuple_names,
                clean_callable_tuple_iterator_names,
            )
            or self._array_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_array_names,
                clean_callable_array_iterator_names,
            )
            or self._dict_view_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_dict_names,
                clean_callable_dict_view_iterator_names,
            )
        )
