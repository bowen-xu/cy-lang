"""Exception lowering 的结构化 effect summary 适配层。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.exception_effect_analysis import HirExceptionEffectAnalyzer
from cyc.hir.exception_effects import (
    CleanupEffect,
    ExceptionEffectReason,
    ExceptionEffectSummary,
    ExceptionTypeSet,
    PayloadBorrowEffect,
)
from cyc.mir.exceptions import HirFunction, HirReturn


class _ExceptionLoweringEffectSummary01:
    """将迁移期 unwind oracles 收敛为 MIR 唯一消费的结构化摘要。"""

    def _function_exception_effect_summary(
        self,
        function: HirFunction,
        visiting: set[int] | None = None,
    ) -> ExceptionEffectSummary:
        active = set() if visiting is None else visiting
        is_root_query = not active
        cache = self._exception_effect_summary_cache
        if is_root_query and id(function) in cache:
            return cache[id(function)]

        legacy_may_unwind = self._legacy_function_may_unwind_in_zero_cost_context(
            function,
            active,
        )
        summary = self._summary_from_unwind_oracles(
            may_unwind=legacy_may_unwind,
            thrown_names=None,
        )
        summary = self._with_control_flow_effects(
            summary,
            self._control_flow_exception_effect_summary(function.body),
        )
        if self._function_is_unsupported_exception_abi_boundary(function):
            summary = self._with_effect_reason(
                summary,
                ExceptionEffectReason.UNSUPPORTED_EXCEPTION_ABI,
            )
        if is_root_query:
            cache[id(function)] = summary
        return summary

    def _audit_function_exception_effect_oracles(
        self,
        function: HirFunction,
    ) -> ExceptionEffectSummary:
        """显式 dual-run 两套迁移期 oracle，不进入正常 lowering 热路径。"""

        may_unwind = self._legacy_function_may_unwind_in_zero_cost_context(
            function,
            set(),
        )
        thrown_names = self._function_unwind_exception_names_in_zero_cost_context(
            function,
            set(),
        )
        return self._summary_from_unwind_oracles(
            may_unwind=may_unwind,
            thrown_names=thrown_names,
        )

    def _summary_from_unwind_oracles(
        self,
        *,
        may_unwind: bool,
        thrown_names: set[str] | None,
    ) -> ExceptionEffectSummary:
        # Step 1：旧 bool scanner 在迁移期仍是行为 oracle，避免结构调整改变 EH。
        if not may_unwind:
            summary = ExceptionEffectSummary.no_effect()
            if thrown_names:
                return self._with_effect_reason(
                    summary,
                    ExceptionEffectReason.LEGACY_ORACLE_DISAGREEMENT,
                )
            return summary

        # Step 2：thrown-type oracle 能给出精确集合时直接投影；未知集合显式建模。
        reasons: set[ExceptionEffectReason] = set()
        if thrown_names:
            thrown_types = ExceptionTypeSet(frozenset(thrown_names))
        else:
            thrown_types = ExceptionTypeSet.unknown()
            reasons.add(ExceptionEffectReason.UNKNOWN_THROWN_TYPE)
            if thrown_names == set():
                reasons.add(ExceptionEffectReason.LEGACY_ORACLE_DISAGREEMENT)
        return ExceptionEffectSummary(
            may_unwind=True,
            thrown_types=thrown_types,
            reasons=frozenset(reasons),
        )

    def _summary_from_thrown_names(
        self,
        thrown_names: set[str] | None,
    ) -> ExceptionEffectSummary:
        if thrown_names is None:
            return ExceptionEffectSummary(
                may_unwind=True,
                thrown_types=ExceptionTypeSet.unknown(),
                reasons=frozenset(
                    {ExceptionEffectReason.UNKNOWN_THROWN_TYPE}
                ),
            )
        if not thrown_names:
            return ExceptionEffectSummary.no_effect()
        return ExceptionEffectSummary.throwing(*sorted(thrown_names))

    def _legacy_thrown_names_from_summary(
        self,
        summary: ExceptionEffectSummary,
    ) -> set[str] | None:
        if summary.thrown_types.includes_unknown:
            return None
        return set(summary.thrown_types.known)

    def _control_flow_exception_effect_summary(
        self,
        body: list[object],
    ) -> ExceptionEffectSummary:
        cache = self._control_flow_effect_summary_cache
        cached = cache.get(id(body))
        if cached is not None:
            return cached
        summary = HirExceptionEffectAnalyzer().analyze_body(body)
        cache[id(body)] = summary
        return summary

    def _with_control_flow_effects(
        self,
        summary: ExceptionEffectSummary,
        control_flow: ExceptionEffectSummary,
    ) -> ExceptionEffectSummary:
        unknown_nodes = summary.unknown_node_types.union(
            control_flow.unknown_node_types
        )
        thrown_types = summary.thrown_types
        reasons = summary.reasons
        if unknown_nodes:
            thrown_types = thrown_types.union(ExceptionTypeSet.unknown())
            reasons = reasons.union(
                {
                    ExceptionEffectReason.UNKNOWN_HIR_NODE,
                    ExceptionEffectReason.UNKNOWN_THROWN_TYPE,
                }
            )
        return ExceptionEffectSummary(
            may_unwind=summary.may_unwind or bool(unknown_nodes),
            thrown_types=thrown_types,
            catch_exit_effects=control_flow.catch_exit_effects,
            cleanup_effects=summary.cleanup_effects,
            payload_borrow_effects=summary.payload_borrow_effects,
            dynamic_call_boundary=summary.dynamic_call_boundary,
            reasons=reasons,
            unknown_node_types=unknown_nodes,
        )

    def _statement_cleanup_effect_summary(
        self,
        statement: object,
        current_function: HirFunction | None,
        visiting: set[int],
    ) -> ExceptionEffectSummary:
        control_flow = HirExceptionEffectAnalyzer().analyze_body([statement])
        if not self._stmt_has_unwind_call_with_cleanup_temporary(
            statement,
            current_function,
            visiting,
        ):
            return self._with_control_flow_effects(
                ExceptionEffectSummary.no_effect(),
                control_flow,
            )
        cleanup_summary = ExceptionEffectSummary(
            may_unwind=True,
            thrown_types=ExceptionTypeSet.unknown(),
            cleanup_effects=frozenset({CleanupEffect.TEMPORARY}),
            reasons=frozenset(
                {
                    ExceptionEffectReason.CLEANUP_MAY_UNWIND,
                    ExceptionEffectReason.UNKNOWN_THROWN_TYPE,
                }
            ),
        )
        return self._with_control_flow_effects(
            cleanup_summary,
            control_flow,
        )

    def _function_payload_borrow_effect_summary(
        self,
        function: HirFunction,
    ) -> ExceptionEffectSummary:
        return self._payload_borrow_effect_summary(
            escapes=self._function_has_unsupported_user_exception_payload_ref_escape(
                function
            )
        )

    def _return_payload_borrow_effect_summary(
        self,
        statement: HirReturn,
        caught_name: str,
        binding_name: str,
        aliases: set[str],
        body: list[object],
    ) -> ExceptionEffectSummary:
        return self._payload_borrow_effect_summary(
            escapes=self._return_escapes_user_exception_payload_ref(
                statement,
                caught_name,
                binding_name,
                aliases,
                body,
            )
        )

    def _payload_borrow_effect_summary(
        self,
        *,
        escapes: bool,
    ) -> ExceptionEffectSummary:
        if not escapes:
            return ExceptionEffectSummary.no_effect()
        return ExceptionEffectSummary(
            payload_borrow_effects=frozenset({PayloadBorrowEffect.ESCAPE}),
            reasons=frozenset({ExceptionEffectReason.PAYLOAD_ESCAPE}),
        )

    def _with_effect_reason(
        self,
        summary: ExceptionEffectSummary,
        reason: ExceptionEffectReason,
    ) -> ExceptionEffectSummary:
        return ExceptionEffectSummary(
            may_unwind=summary.may_unwind,
            thrown_types=summary.thrown_types,
            catch_exit_effects=summary.catch_exit_effects,
            cleanup_effects=summary.cleanup_effects,
            payload_borrow_effects=summary.payload_borrow_effects,
            dynamic_call_boundary=summary.dynamic_call_boundary,
            reasons=summary.reasons.union({reason}),
            unknown_node_types=summary.unknown_node_types,
        )
