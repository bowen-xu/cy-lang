"""Analyze whether user exception payload references outlive the zero-cost catch lifetime."""

from __future__ import annotations

from cyc.hir.nodes import HirFunction, HirReturn, HirStatement, HirTry
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_contract import DYNAMIC_PAYLOAD_CLEANUP_CLASS_NAME

__all__: list[str] = ["ExceptionPayloadEscapeAnalysisMixin"]


class ExceptionPayloadEscapeAnalysisMixin:
    """Aggregate payload reference escape, mutable use, and persistent storage risks."""

    def _function_has_unsupported_user_exception_payload_ref_escape(
        self: ExceptionAnalysisHost,
        func: HirFunction,
    ) -> bool:
        for statement in self._walk_statements(func.body):
            if not isinstance(statement, HirTry):
                continue
            for caught_name, binding_name, body in statement.except_clauses:
                if not binding_name or caught_name not in self._class_fields:
                    continue
                aliases = self._except_binding_record_view_alias_info(
                    binding_name,
                    body,
                )[0]
                if self._catch_body_has_unsupported_payload_ref_escape(
                    caught_name,
                    binding_name,
                    body,
                    aliases,
                ):
                    return True
        return False

    def _catch_body_has_unsupported_payload_ref_escape(
        self: ExceptionAnalysisHost,
        caught_name: str,
        binding_name: str,
        body: list[HirStatement],
        aliases: set[str],
    ) -> bool:
        for statement in self._walk_statements(body):
            if self._stmt_mutates_user_exception_payload_ref(
                statement,
                caught_name,
                binding_name,
                aliases,
                body,
            ):
                return True
            if self._stmt_stores_user_exception_payload_ref_to_persistent_storage(
                statement,
                caught_name,
                binding_name,
                aliases,
                body,
            ):
                return True
            if self._stmt_passes_user_exception_payload_ref_to_call(
                statement,
                caught_name,
                binding_name,
                aliases,
                body,
            ):
                return True
            if isinstance(statement, HirReturn) and (
                self._return_escapes_user_exception_payload_ref(
                    statement,
                    caught_name,
                    binding_name,
                    aliases,
                    body,
                )
            ):
                return True
        return False

    def _zero_cost_catch_payload_class_name(
        self: ExceptionAnalysisHost,
        caught_name: str | None,
    ) -> str | None:
        if caught_name in self._class_fields:
            return caught_name
        return None

    def _zero_cost_catch_cleanup_class_name(
        self: ExceptionAnalysisHost,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> str | None:
        payload_class_name = self._zero_cost_catch_payload_class_name(caught_name)
        if payload_class_name is not None:
            return payload_class_name
        if self._thrown_names_may_include_user_payload(caught_name, thrown_names):
            return DYNAMIC_PAYLOAD_CLEANUP_CLASS_NAME
        return None
