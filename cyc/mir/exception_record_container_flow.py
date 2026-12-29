"""Recursive safety and parameter analysis for exception record container views."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from cyc.hir.nodes import (
    HirCall,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirNode,
    HirParam,
    HirStatement,
    HirVarDecl,
)
from cyc.hir.traversal import direct_hir_children
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_catch_binding_contract import RecordIdentityVisitKey
from cyc.mir.exception_contract import ExceptBindingUseKind
from cyc.mir.exception_record_base_queries import ExceptionRecordBaseQueries

__all__: list[str] = ["ExceptionRecordContainerFlowAnalyzer"]


@dataclass(slots=True)
class ExceptionRecordContainerFlowAnalyzer:
    """Encapsulate recursive safety closures for exception record container views."""

    host: ExceptionAnalysisHost
    queries: ExceptionRecordBaseQueries
    record_param_use_kind: Callable[
        [HirFunction, HirParam, set[tuple[int, str]] | None],
        ExceptBindingUseKind,
    ]
    record_expr_use_kind: Callable[
        [set[str], HirNode | None, set[tuple[int, str]] | None],
        ExceptBindingUseKind,
    ]
    stmt_redefines_name: Callable[[HirStatement, str], bool]

    def expr_exception_record_container_view_call_use_kind(
        self,
        container_names: set[str],
        expr: HirExpression | None,
        visiting: set[RecordIdentityVisitKey] | None = None,
    ) -> ExceptBindingUseKind:
        """Run exception record flow analysis `expr_exception_record_container_view_call_use_kind`."""
        if not container_names or not isinstance(expr, HirCall):
            return ExceptBindingUseKind.UNUSED
        if visiting is None:
            visiting = set()
        targets = self.host._call_target_functions(expr)
        if not targets:
            return ExceptBindingUseKind.UNUSED
        use_kind = ExceptBindingUseKind.UNUSED
        for resolved in targets:
            target_use_kind = (
                self.expr_exception_record_container_view_call_target_use_kind(
                    container_names, expr, resolved, visiting=visiting
                )
            )
            if target_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self.queries.merge_except_binding_use_kinds(
                use_kind, target_use_kind
            )
        return use_kind

    def expr_exception_record_container_view_call_target_use_kind(
        self,
        container_names: set[str],
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[tuple[int, str]],
    ) -> ExceptBindingUseKind:
        """Execute a recursive substep of exception record flow analysis."""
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
        use_kind = ExceptBindingUseKind.UNUSED
        for index, arg in enumerate(expr.args):
            if not self.host._expr_references_names(arg, container_names):
                continue
            param_index = index + receiver_offset
            if isinstance(arg, HirNameRef) and arg.name in container_names:
                if param_index >= len(params):
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if self.exception_record_container_param_is_safe(
                    resolved, params[param_index], payload_field_allowed=False
                ):
                    use_kind = self.queries.merge_except_binding_use_kinds(
                        use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                    )
                    continue
                if self.exception_record_container_param_is_safe(
                    resolved, params[param_index], payload_field_allowed=True
                ):
                    use_kind = self.queries.merge_except_binding_use_kinds(
                        use_kind, ExceptBindingUseKind.PAYLOAD_FIELD
                    )
                    continue
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            if not any(
                self.queries.expr_is_exception_record_container_literal_index_path(
                    arg, container_name
                )
                for container_name in container_names
            ):
                arg_use_kind = self._non_record_container_arg_use_kind(
                    arg, container_names
                )
                if arg_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                use_kind = self.queries.merge_except_binding_use_kinds(
                    use_kind, arg_use_kind
                )
                continue
            if param_index >= len(params):
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self.record_param_use_kind(
                resolved, params[param_index], visiting
            )
            if param_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self.queries.merge_except_binding_use_kinds(
                use_kind, param_use_kind
            )
        for name, arg in (expr.kwargs or {}).items():
            if not self.host._expr_references_names(arg, container_names):
                continue
            param = next((param for param in params if param.name == name), None)
            if isinstance(arg, HirNameRef) and arg.name in container_names:
                if param is None:
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if self.exception_record_container_param_is_safe(
                    resolved, param, payload_field_allowed=False
                ):
                    use_kind = self.queries.merge_except_binding_use_kinds(
                        use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                    )
                    continue
                if self.exception_record_container_param_is_safe(
                    resolved, param, payload_field_allowed=True
                ):
                    use_kind = self.queries.merge_except_binding_use_kinds(
                        use_kind, ExceptBindingUseKind.PAYLOAD_FIELD
                    )
                    continue
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            if not any(
                self.queries.expr_is_exception_record_container_literal_index_path(
                    arg, container_name
                )
                for container_name in container_names
            ):
                arg_use_kind = self._non_record_container_arg_use_kind(
                    arg, container_names
                )
                if arg_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                use_kind = self.queries.merge_except_binding_use_kinds(
                    use_kind, arg_use_kind
                )
                continue
            if param is None:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self.record_param_use_kind(resolved, param, visiting)
            if param_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self.queries.merge_except_binding_use_kinds(
                use_kind, param_use_kind
            )
        return use_kind

    def _non_record_container_arg_use_kind(
        self,
        arg: HirExpression,
        container_names: set[str],
    ) -> ExceptBindingUseKind:
        use_kind = ExceptBindingUseKind.UNUSED
        for container_name in container_names:
            if not self.host._expr_references_names(arg, {container_name}):
                continue
            if self.expr_references_exception_record_container_only_as_safe_view(
                arg, container_name, payload_field_allowed=False
            ):
                use_kind = self.queries.merge_except_binding_use_kinds(
                    use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                )
                continue
            if self.expr_references_exception_record_container_only_as_safe_view(
                arg, container_name, payload_field_allowed=True
            ):
                use_kind = self.queries.merge_except_binding_use_kinds(
                    use_kind, ExceptBindingUseKind.PAYLOAD_FIELD
                )
                continue
            return ExceptBindingUseKind.DYNAMIC_PAYLOAD
        return use_kind


    def stmt_is_safe_exception_record_container_view_literal(
        self,
        stmt: HirStatement,
        record_names: set[str],
        remaining_statements: list[HirStatement],
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        """Run exception record flow analysis `stmt_is_safe_exception_record_container_view_literal`."""
        if not (
            isinstance(stmt, HirVarDecl)
            and (not stmt.is_global)
            and (not stmt.is_nonlocal)
            and (stmt.initializer is not None)
            and self.queries.expr_is_exception_record_container_aggregate_literal(
                stmt.initializer, record_names
            )
        ):
            return False
        local_name = stmt.name
        for later in remaining_statements:
            if self.stmt_redefines_name(later, local_name):
                return False
            if (
                self.queries.except_binding_container_literal_alias_name(
                    later, {local_name}
                )
                is not None
            ):
                continue
            for expr in self.host._stmt_expressions(later):
                if self.host._expr_references_names(expr, {local_name}) and (
                    not self.expr_references_exception_record_container_only_as_safe_view(
                        expr,
                        local_name,
                        payload_field_allowed=payload_field_allowed,
                        direct_container_payload_field_allowed=(
                            direct_container_payload_field_allowed
                        ),
                    )
                ):
                    return False
        return True

    def expr_references_exception_record_container_only_as_safe_view(
        self,
        expr: HirExpression | None,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        """Execute a recursive substep of exception record flow analysis."""
        if not isinstance(expr, HirExpression):
            return True
        if not self.host._expr_references_names(expr, {local_name}):
            return True
        if self.expr_is_safe_exception_record_container_view(
            expr,
            local_name,
            payload_field_allowed=payload_field_allowed,
            direct_container_payload_field_allowed=direct_container_payload_field_allowed,
        ):
            return True
        children = [
            child
            for child in direct_hir_children(expr)
            if isinstance(child, HirExpression)
        ]
        if not children:
            return False
        return all(
            self.expr_references_exception_record_container_only_as_safe_view(
                child,
                local_name,
                payload_field_allowed=payload_field_allowed,
                direct_container_payload_field_allowed=direct_container_payload_field_allowed,
            )
            for child in children
        )

    def expr_is_safe_exception_record_container_view(
        self,
        expr: HirExpression | None,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        """Run exception record flow analysis `expr_is_safe_exception_record_container_view`."""
        if (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and (expr.callee.name == "len")
            and (len(expr.args) == 1)
            and (not expr.kwargs)
            and (not expr.kw_unpack_args)
        ):
            arg = expr.args[0]
            return (
                isinstance(arg, HirNameRef)
                and arg.name == local_name
                or self.queries.expr_is_safe_exception_record_container_message_view(
                    arg, local_name
                )
            )
        if isinstance(expr, HirCall):
            return self.expr_is_safe_exception_record_container_view_call(
                expr, local_name, payload_field_allowed=payload_field_allowed
            )
        if (
            payload_field_allowed
            and self.queries.expr_is_exception_record_container_payload_view(
                expr, local_name
            )
        ):
            return True
        if (
            direct_container_payload_field_allowed
            and self.queries.expr_is_direct_exception_record_container_payload_field(
                expr, local_name
            )
        ):
            return True
        # Only checks record type without reading payload; subexpressions traversed by the guard are also safe.
        if self.queries.expr_is_exception_record_container_type_guard_view(
            expr, local_name
        ):
            return True
        return self.queries.expr_is_safe_exception_record_container_field_view(
            expr, local_name
        )

    def expr_is_safe_exception_record_container_view_call(
        self, expr: HirCall, local_name: str, *, payload_field_allowed: bool = False
    ) -> bool:
        """Run exception record flow analysis `expr_is_safe_exception_record_container_view_call`."""
        if expr.kw_unpack_args or expr.runtime_kwarg_sources:
            return False
        targets = self.host._call_target_functions(expr)
        if not targets:
            return False
        for resolved in targets:
            if not self.exception_record_container_view_call_target_is_safe(
                expr, resolved, local_name, payload_field_allowed=payload_field_allowed
            ):
                return False
        return True

    def exception_record_container_view_call_target_is_safe(
        self,
        expr: HirCall,
        resolved: HirFunction,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
    ) -> bool:
        """Run exception record flow analysis `exception_record_container_view_call_target_is_safe`."""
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
        saw_record_arg = False
        for index, arg in enumerate(expr.args):
            if not self.host._expr_references_names(arg, {local_name}):
                continue
            param_index = index + receiver_offset
            if param_index >= len(params):
                return False
            if isinstance(arg, HirNameRef) and arg.name == local_name:
                if not self.exception_record_container_param_is_safe(
                    resolved,
                    params[param_index],
                    payload_field_allowed=payload_field_allowed,
                ):
                    return False
            else:
                if not self.queries.expr_is_exception_record_container_literal_index_path(
                    arg, local_name
                ):
                    return False
                if not self.exception_record_container_view_param_is_safe(
                    resolved,
                    params[param_index],
                    payload_field_allowed=payload_field_allowed,
                ):
                    return False
            saw_record_arg = True
        for arg_name, arg in (expr.kwargs or {}).items():
            if not self.host._expr_references_names(arg, {local_name}):
                continue
            param = next((param for param in params if param.name == arg_name), None)
            if param is None:
                return False
            if isinstance(arg, HirNameRef) and arg.name == local_name:
                if not self.exception_record_container_param_is_safe(
                    resolved, param, payload_field_allowed=payload_field_allowed
                ):
                    return False
            else:
                if not self.queries.expr_is_exception_record_container_literal_index_path(
                    arg, local_name
                ):
                    return False
                if not self.exception_record_container_view_param_is_safe(
                    resolved, param, payload_field_allowed=payload_field_allowed
                ):
                    return False
            saw_record_arg = True
        return saw_record_arg

    def exception_record_container_view_param_is_safe(
        self, func: HirFunction, param: HirParam, *, payload_field_allowed: bool = False
    ) -> bool:
        """Run exception record flow analysis `exception_record_container_view_param_is_safe`."""
        use_kind = self.record_param_use_kind(func, param, None)
        allowed = {
            ExceptBindingUseKind.UNUSED,
            ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }
        if payload_field_allowed:
            allowed.add(ExceptBindingUseKind.PAYLOAD_FIELD)
        return use_kind in allowed

    def exception_record_container_param_is_safe(
        self,
        func: HirFunction,
        param: HirParam,
        *,
        payload_field_allowed: bool = False,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        """Run exception record flow analysis `exception_record_container_param_is_safe`."""
        if not self.queries.type_contains_exception_record_view(
            param.type_annotation or param.resolved_type
        ):
            return False
        if visiting is None:
            visiting = set()
        key = (id(func), param.name, "container")
        if key in visiting:
            return False
        visiting.add(key)
        container_names = {param.name}
        record_names: set[str] = set()
        try:
            for stmt in self.host._walk_statements(func.body):
                for container_name in tuple(container_names):
                    if self.stmt_redefines_name(stmt, container_name):
                        return False
                alias_name = self.queries.except_binding_container_literal_alias_name(
                    stmt, container_names
                )
                if alias_name is not None:
                    record_names.add(alias_name)
                    continue
                for expr in self.host._stmt_expressions(stmt):
                    if self.host._expr_references_names(expr, container_names) and (
                        not self.expr_references_exception_record_container_only_as_safe_view(
                            expr,
                            param.name,
                            payload_field_allowed=payload_field_allowed,
                            direct_container_payload_field_allowed=True,
                        )
                    ):
                        return False
                    if self.host._expr_references_names(expr, record_names):
                        use_kind = self.record_expr_use_kind(record_names, expr, None)
                        allowed = {
                            ExceptBindingUseKind.UNUSED,
                            ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                        }
                        if payload_field_allowed:
                            allowed.add(ExceptBindingUseKind.PAYLOAD_FIELD)
                        if use_kind not in allowed:
                            return False
            return True
        finally:
            visiting.remove(key)
