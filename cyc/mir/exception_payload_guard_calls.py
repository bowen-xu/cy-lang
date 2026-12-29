"""Recursively propagate exception payload type guards across function calls."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirExpression,
    HirFunction,
    HirParam,
    HirStatement,
    HirUnsafeCastExpr,
)
from cyc.hir.traversal import direct_hir_children
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_record_alias_queries import ExceptionRecordAliasQueries
from cyc.mir.exception_record_base_queries import ExceptionRecordBaseQueries
from cyc.mir.exception_record_flow_analyzer import ExceptionRecordFlowAnalyzer

__all__: list[str] = ["ExceptionPayloadGuardCallAnalyzer"]


class _PayloadGuardOwner(Protocol):
    """Declare the minimal capability required for call recursion back into the main guard analyzer."""

    def statements_payload_field_uses_are_type_guarded(
        self,
        statements: list[HirStatement],
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        """Scan payload field uses in the callee body."""

        ...


@dataclass(slots=True)
class ExceptionPayloadGuardCallAnalyzer:
    """Encapsulate recursive propagation of payload guards across function call boundaries."""

    host: ExceptionAnalysisHost
    queries: ExceptionRecordBaseQueries
    flow: ExceptionRecordFlowAnalyzer
    aliases: ExceptionRecordAliasQueries
    owner: _PayloadGuardOwner | None = None

    def bind_owner(self, owner: _PayloadGuardOwner) -> None:
        """Bind back to the main guard analyzer to scan callee bodies."""

        self.owner = owner

    def _owner(self) -> _PayloadGuardOwner:
        """Return the bound main guard analyzer."""

        if self.owner is None:
            raise RuntimeError("payload guard call analyzer is not attached")
        return self.owner

    def expr_payload_field_uses_match_type_guard(
        self,
        expr: HirExpression | None,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None = None,
        visiting: set[tuple[int, str, tuple[str, ...]]] | None = None,
    ) -> bool:
        """Run the exception payload guard analysis "expr_payload_field_uses_match_type_guard"."""
        if not isinstance(expr, HirExpression):
            return True
        if visiting is None:
            visiting = set()
        if isinstance(expr, HirCall) and (
            self.host._expr_references_names(expr, record_names)
            or (
                container_names is not None
                and self.host._expr_references_names(expr, container_names)
            )
        ):
            return self.exception_record_call_payload_uses_match_type_guard(
                expr,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            )
        if isinstance(
            expr, HirUnsafeCastExpr
        ) and self.host._expr_is_record_payload_attr(
            record_names, expr.value, container_names=container_names
        ):
            class_name = self.queries.hir_type_user_exception_class_name(
                expr.target_type
            )
            return class_name in guarded_classes
        if self.host._expr_is_record_payload_attr(
            record_names, expr, container_names=container_names
        ):
            return False
        return all(
            self.expr_payload_field_uses_match_type_guard(
                child,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            )
            for child in direct_hir_children(expr)
            if isinstance(child, HirExpression)
        )

    def exception_record_call_payload_uses_match_type_guard(
        self,
        expr: HirCall,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None,
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
        """Run the exception payload guard analysis "exception_record_call_payload_uses_match_type_guard"."""
        if expr.kw_unpack_args or expr.runtime_kwarg_sources:
            return False
        targets = self.host._call_target_functions(expr)
        if not targets:
            return False
        for resolved in targets:
            if not self.exception_record_call_target_payload_uses_match_type_guard(
                expr,
                resolved,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            ):
                return False
        return True

    def exception_record_call_target_payload_uses_match_type_guard(
        self,
        expr: HirCall,
        resolved: HirFunction,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None,
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
        """Execute a recursive substep of exception payload guard analysis."""
        params = [
            param
            for param in resolved.params
            if not param.is_args and (not param.is_kwargs)
        ]
        receiver_offset = (
            1
            if params
            and params[0].name == "self"
            and (len(params) == len(expr.args) + 1)
            else 0
        )
        saw_checked_arg = False
        if self.host._expr_references_names(expr.callee, record_names) or (
            container_names is not None
            and self.host._expr_references_names(expr.callee, container_names)
        ):
            if not isinstance(expr.callee, HirAttr):
                return False
            if self.flow.expr_is_exception_record_view_expr(
                expr.callee.obj, record_names, container_names
            ):
                return False
            if not self.expr_payload_field_uses_match_type_guard(
                expr.callee.obj,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            ):
                return False
            saw_checked_arg = True
        for index, arg in enumerate(expr.args):
            if not (
                self.host._expr_references_names(arg, record_names)
                or (
                    container_names is not None
                    and self.host._expr_references_names(arg, container_names)
                )
            ):
                continue
            if not self.flow.expr_is_exception_record_view_expr(
                arg, record_names, container_names
            ):
                if not self.expr_payload_field_uses_match_type_guard(
                    arg,
                    record_names,
                    guarded_classes,
                    container_names=container_names,
                    visiting=visiting,
                ):
                    return False
                saw_checked_arg = True
                continue
            param_index = index + receiver_offset
            if param_index >= len(params):
                return False
            if not self.exception_record_param_payload_uses_match_type_guard(
                resolved, params[param_index], guarded_classes, visiting=visiting
            ):
                return False
            saw_checked_arg = True
        for name, arg in (expr.kwargs or {}).items():
            if not (
                self.host._expr_references_names(arg, record_names)
                or (
                    container_names is not None
                    and self.host._expr_references_names(arg, container_names)
                )
            ):
                continue
            if not self.flow.expr_is_exception_record_view_expr(
                arg, record_names, container_names
            ):
                if not self.expr_payload_field_uses_match_type_guard(
                    arg,
                    record_names,
                    guarded_classes,
                    container_names=container_names,
                    visiting=visiting,
                ):
                    return False
                saw_checked_arg = True
                continue
            param = next((param for param in params if param.name == name), None)
            if param is None:
                return False
            if not self.exception_record_param_payload_uses_match_type_guard(
                resolved, param, guarded_classes, visiting=visiting
            ):
                return False
            saw_checked_arg = True
        return saw_checked_arg

    def exception_record_param_payload_uses_match_type_guard(
        self,
        func: HirFunction,
        param: HirParam,
        guarded_classes: set[str],
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
        """Run the exception payload guard analysis "exception_record_param_payload_uses_match_type_guard"."""
        if not self.queries.is_exception_record_type(
            param.type_annotation or param.resolved_type
        ):
            return False
        key = (id(func), param.name, tuple(sorted(guarded_classes)))
        if key in visiting:
            return True
        visiting.add(key)
        try:
            aliases = self.aliases.except_binding_alias_closure(param.name, func.body)
            record_names = {param.name, *aliases}
            ok, _has_payload, _terminates = (
                self._owner().statements_payload_field_uses_are_type_guarded(
                    func.body,
                    param.name,
                    aliases,
                    record_names,
                    container_names=set(),
                    guarded_classes=guarded_classes,
                )
            )
            return ok
        finally:
            visiting.remove(key)
