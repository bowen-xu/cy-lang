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
from cyc.mir.exceptions import HirCall, HirFunction, HirReturn, HirTry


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

        thrown_names = self._function_unwind_exception_names_in_zero_cost_context(
            function,
            active,
        )
        summary = self._summary_from_thrown_names(thrown_names)
        summary = ExceptionEffectSummary.join(
            summary,
            self._body_conservative_unwind_effect_summary(
                function.body,
                function,
                active,
            ),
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

    def _body_exception_effect_summary(
        self,
        body: list[object],
        current_function: HirFunction,
        visiting: set[int],
    ) -> ExceptionEffectSummary:
        thrown_names = self._body_unwind_exception_names_in_zero_cost_context(
            body,
            current_function,
            visiting,
        )
        summary = ExceptionEffectSummary.join(
            self._summary_from_thrown_names(thrown_names),
            self._body_conservative_unwind_effect_summary(
                body,
                current_function,
                visiting,
            ),
        )
        return self._with_control_flow_effects(
            summary,
            self._control_flow_exception_effect_summary(body),
        )

    def _try_exception_effect_summary(
        self,
        statement: HirTry,
        current_function: HirFunction,
        visiting: set[int],
    ) -> ExceptionEffectSummary:
        thrown_names = self._try_unwind_exception_names_in_zero_cost_context(
            statement,
            current_function,
            visiting,
        )
        return self._with_control_flow_effects(
            self._summary_from_thrown_names(thrown_names),
            HirExceptionEffectAnalyzer().analyze_body([statement]),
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

    def _body_conservative_unwind_effect_summary(
        self,
        body: list[object],
        current_function: HirFunction,
        visiting: set[int],
    ) -> ExceptionEffectSummary:
        if id(current_function) in visiting:
            return ExceptionEffectSummary.no_effect()
        visiting.add(id(current_function))
        try:
            for statement in self._walk_statements(body):
                for expression in self._stmt_expressions(statement):
                    for node in self._walk_expressions(expression):
                        if not isinstance(node, HirCall):
                            continue
                        if self._call_is_known_no_unwind_builtin_name(node):
                            return self._conservative_unwind_boundary_summary()
                        for target in self._call_target_functions(node):
                            if target is current_function or id(target) in visiting:
                                continue
                            target_summary = self._function_exception_effect_summary(
                                target,
                                visiting,
                            )
                            if (
                                target_summary.may_unwind
                                and not target_summary.thrown_types.may_unwind
                            ):
                                return self._conservative_unwind_boundary_summary()
            return ExceptionEffectSummary.no_effect()
        finally:
            visiting.remove(id(current_function))

    def _conservative_unwind_boundary_summary(
        self,
    ) -> ExceptionEffectSummary:
        return ExceptionEffectSummary(
            may_unwind=True,
            reasons=frozenset(
                {ExceptionEffectReason.CONSERVATIVE_UNWIND_BOUNDARY}
            ),
        )

    def _metadata_expr_exception_effect_summary(
        self,
        expression: object,
        visiting: set[int],
    ) -> ExceptionEffectSummary:
        return ExceptionEffectSummary.join(
            *(
                self._function_exception_effect_summary(target, visiting)
                for target in self._metadata_expr_target_functions(expression)
            )
        )

    def _metadata_stmt_exception_effect_summary(
        self,
        statement: object,
        visiting: set[int],
    ) -> ExceptionEffectSummary:
        return ExceptionEffectSummary.join(
            *(
                self._function_exception_effect_summary(target, visiting)
                for target in self._metadata_stmt_target_functions(statement)
            )
        )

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
