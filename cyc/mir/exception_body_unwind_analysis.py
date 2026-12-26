"""Accumulate the zero-cost unwind exception set along a sequence of body statements."""

from __future__ import annotations

from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirAssign,
    HirFor,
    HirFunction,
    HirFuncType,
    HirNameRef,
    HirStatement,
    HirTry,
    HirVarDecl,
)
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState
from cyc.mir.exception_unwind_host import ExceptionUnwindHost
from cyc.mir.ir import MirFunction
from cyc.mir.zero_cost_analysis_memo import remembered_analysis

__all__: list[str] = ["ExceptionBodyUnwindAnalysisMixin"]


class ExceptionBodyUnwindAnalysisMixin:
    """Maintain clean callable proofs within a body and accumulate potentially propagated exceptions."""

    def _update_clean_callable_context_from_for_stmt(
        self: ExceptionUnwindHost,
        stmt: HirFor,
        *,
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
    ) -> None:
        """Propagate target types from a for-loop source container into the clean callable context."""
        clean_callable_names.update(
            self._clean_callable_targets_from_list_loop(
                stmt,
                clean_callable_list_names,
                clean_callable_tuple_names,
                clean_callable_dict_names,
            )
        )
        clean_callable_list_names.update(
            self._clean_callable_list_targets_from_list_loop(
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
            self._clean_callable_targets_from_dict_view_loop(
                stmt, clean_callable_dict_names
            )
        )
        clean_callable_list_names.update(
            self._clean_callable_list_targets_from_dict_view_loop(
                stmt, clean_callable_dict_names
            )
        )
        clean_callable_dict_names.update(
            self._clean_callable_dict_targets_from_dict_view_loop(
                stmt, clean_callable_dict_names
            )
        )
        clean_callable_tuple_names.update(
            self._clean_callable_tuple_targets_from_dict_items_loop(
                stmt, clean_callable_dict_names
            )
        )
        clean_callable_names.update(
            self._clean_callable_targets_from_tuple_loop(
                stmt, clean_callable_tuple_names
            )
        )
        clean_callable_names.update(
            self._clean_callable_targets_from_list_iterator_loop(
                stmt, clean_callable_list_iterator_names
            )
        )
        clean_callable_names.update(
            self._clean_callable_targets_from_set_iterator_loop(
                stmt, clean_callable_set_iterator_names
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

    def _update_body_unwind_context_from_stmt(
        self: ExceptionUnwindHost,
        stmt: HirStatement,
        *,
        record_view_reraise_names: set[str],
        record_view_container_names: set[str],
        legacy_callable_boundary_names: set[str],
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_set_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_array_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
    ) -> bool:
        """Update alias/container/callable state after a single statement and return whether execution can fall through."""
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        if alias_name is not None and source_name in record_view_reraise_names:
            record_view_reraise_names.add(alias_name)
        if (
            isinstance(stmt, HirVarDecl)
            and not stmt.is_global
            and not stmt.is_nonlocal
            and stmt.initializer is not None
            and self._expr_is_exception_record_container_aggregate_literal(
                stmt.initializer,
                record_view_reraise_names,
            )
        ):
            record_view_container_names.add(stmt.name)
        self._update_clean_callable_context_from_stmt(
            stmt,
            clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
        )
        self._update_legacy_callable_boundary_context_from_stmt(
            stmt, legacy_callable_boundary_names
        )
        return self._function_support_stmt_can_fallthrough(stmt)

    def _body_unwind_exception_names_in_zero_cost_context(
        self: ExceptionUnwindHost,
        body: list[HirStatement],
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
        bare_raise_exception_names: set[str] | None = None,
        record_view_reraise_names: set[str] | None = None,
        record_view_container_names: set[str] | None = None,
    ) -> set[str] | None:
        names: set[str] = set()
        clean_context = self._normalized_clean_callable_context(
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
        )
        clean_callable_names = clean_context["clean_callable_names"]
        clean_callable_list_names = clean_context["clean_callable_list_names"]
        clean_callable_dict_names = clean_context["clean_callable_dict_names"]
        clean_callable_set_names = clean_context["clean_callable_set_names"]
        clean_callable_tuple_names = clean_context["clean_callable_tuple_names"]
        clean_callable_array_names = clean_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = clean_context[
            "clean_callable_list_iterator_names"
        ]
        clean_callable_set_iterator_names = clean_context[
            "clean_callable_set_iterator_names"
        ]
        clean_callable_tuple_iterator_names = clean_context[
            "clean_callable_tuple_iterator_names"
        ]
        clean_callable_array_iterator_names = clean_context[
            "clean_callable_array_iterator_names"
        ]
        clean_callable_dict_view_iterator_names = clean_context[
            "clean_callable_dict_view_iterator_names"
        ]
        legacy_callable_boundary_names = set(
            set()
            if legacy_callable_boundary_names is None
            else legacy_callable_boundary_names
        )
        record_view_reraise_names = (
            set()
            if record_view_reraise_names is None
            else set(record_view_reraise_names)
        )
        record_view_container_names = (
            set()
            if record_view_container_names is None
            else set(record_view_container_names)
        )
        for stmt in body:
            for container_name in tuple(record_view_container_names):
                if self._stmt_redefines_name(stmt, container_name):
                    record_view_container_names.discard(container_name)
            if isinstance(stmt, HirFor):
                self._update_clean_callable_context_from_for_stmt(
                    stmt,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                )
            stmt_names = self._stmt_unwind_exception_names_in_zero_cost_context(
                stmt,
                current_func,
                visiting,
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
                bare_raise_exception_names=bare_raise_exception_names,
                record_view_reraise_names=record_view_reraise_names,
                record_view_container_names=record_view_container_names,
            )
            if stmt_names is None:
                return None
            names.update(stmt_names)
            if not self._update_body_unwind_context_from_stmt(
                stmt,
                record_view_reraise_names=record_view_reraise_names,
                record_view_container_names=record_view_container_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            ):
                return names
        return names

    def _update_legacy_callable_boundary_context_from_stmt(
        self: ExceptionUnwindHost,
        stmt: HirStatement,
        legacy_callable_boundary_names: set[str],
    ) -> None:
        if isinstance(stmt, HirVarDecl):
            decl_type = stmt.type_annotation or stmt.resolved_type
            if not isinstance(self._canonical_type(decl_type), HirFuncType):
                return
            force_legacy_callable_storage = (
                self._callable_decl_has_later_legacy_redefinition(stmt)
            )
            initializer_is_clean_callable = (
                self._expr_is_clean_callable_value_or_storage_element(
                    stmt.initializer,
                    clean_callable_names=set(),
                    clean_callable_list_names=set(),
                    clean_callable_dict_names=set(),
                    clean_callable_tuple_names=set(),
                )
                or (
                    isinstance(stmt.function_alias_target, HirFunction)
                    and self._callable_target_can_use_clean_abi(
                        stmt.function_alias_target
                    )
                )
            )
            if self._expr_is_legacy_callable_boundary_source(stmt.initializer) or (
                force_legacy_callable_storage and initializer_is_clean_callable
            ):
                legacy_callable_boundary_names.add(stmt.name)
            else:
                legacy_callable_boundary_names.discard(stmt.name)
            return
        if isinstance(stmt, HirAssign):
            target_name = (
                stmt.target.name if isinstance(stmt.target, HirNameRef) else None
            )
            if not target_name:
                return
            target_type = self._canonical_type(stmt.target.resolved_type)
            if not isinstance(target_type, HirFuncType):
                return
            if self._expr_is_legacy_callable_boundary_source(stmt.value):
                legacy_callable_boundary_names.add(target_name)
            else:
                legacy_callable_boundary_names.discard(target_name)

    def _zero_cost_try_body_thrown_names(
        self: ExceptionUnwindHost,
        stmt: HirTry,
        current_func: HirFunction | MirFunction | None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None = None,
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
        bare_raise_exception_names: set[str] | None = None,
        record_view_reraise_names: set[str] | None = None,
        record_view_container_names: set[str] | None = None,
    ) -> set[str] | None:
        summary = self._zero_cost_try_body_effect_summary(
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
            bare_raise_exception_names=bare_raise_exception_names,
            record_view_reraise_names=record_view_reraise_names,
            record_view_container_names=record_view_container_names,
        )
        return self._legacy_thrown_names_from_summary(summary)

    @remembered_analysis
    def _zero_cost_try_body_effect_summary(
        self: ExceptionUnwindHost,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None = None,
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
        bare_raise_exception_names: set[str] | None = None,
        record_view_reraise_names: set[str] | None = None,
        record_view_container_names: set[str] | None = None,
    ) -> ExceptionEffectSummary:
        # These three parameters belong to the legacy effect-summary API; currently summary only consumes callable proofs.
        del bare_raise_exception_names
        del record_view_reraise_names
        del record_view_container_names
        analysis_function = (
            current_func
            if isinstance(current_func, HirFunction)
            else self._current_hir_func
        )
        if analysis_function is None:
            return self._with_control_flow_effects(
                self._summary_from_thrown_names(None),
                self._control_flow_exception_effect_summary(stmt.body),
            )
        thrown_names = self._body_unwind_exception_names_in_zero_cost_context(
            stmt.body,
            analysis_function,
            visiting if visiting is not None else set(),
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
        return self._with_control_flow_effects(
            self._summary_from_thrown_names(thrown_names),
            self._control_flow_exception_effect_summary(stmt.body),
        )
