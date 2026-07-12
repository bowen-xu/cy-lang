"""Exception lowering 的 catch_binding_analysis 职责分片 7。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAssign,
    HirCall,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirRaise,
    HirUnsafeCastExpr,
    HirVarDecl,
    _ExceptBindingUseKind,
    direct_hir_children,
)

class _ExceptionLoweringCatchBindingAnalysis07:
    """封装 catch_binding_analysis 相关的 zero-cost EH 行为。"""

    def _expr_exception_record_container_view_call_target_use_kind(
        self,
        container_names: set[str],
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[tuple[int, str]],
    ) -> _ExceptBindingUseKind:
        params = [
            param for param in getattr(resolved, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        receiver_offset = (
            1
            if params and getattr(params[0], "name", None) == "self" and len(params) == len(expr.args) + 1
            else 0
        )
        use_kind = _ExceptBindingUseKind.UNUSED
        for index, arg in enumerate(expr.args):
            if not self._expr_references_names(arg, container_names):
                continue
            if not any(
                self._expr_is_exception_record_container_literal_index_path(arg, container_name)
                for container_name in container_names
            ):
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_index = index + receiver_offset
            if param_index >= len(params):
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self._exception_record_param_use_kind(resolved, params[param_index], visiting=visiting)
            if param_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, param_use_kind)
        for name, arg in (expr.kwargs or {}).items():
            if not self._expr_references_names(arg, container_names):
                continue
            if not any(
                self._expr_is_exception_record_container_literal_index_path(arg, container_name)
                for container_name in container_names
            ):
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param = next((param for param in params if param.name == name), None)
            if param is None:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self._exception_record_param_use_kind(resolved, param, visiting=visiting)
            if param_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, param_use_kind)
        return use_kind

    def _exception_record_param_use_kind(
        self,
        func: HirFunction,
        param,
        visiting: set[tuple[int, str]] | None = None,
    ) -> _ExceptBindingUseKind:
        if not self._is_exception_record_type(param.type_annotation or getattr(param, "resolved_type", None)):
            return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
        if visiting is None:
            visiting = set()
        key = (id(func), param.name)
        if key in visiting:
            # A recursive call that passes the record through the same
            # parameter is view-only unless another path actually inspects or
            # escapes the payload. The rest of the scan still raises the use
            # kind to DYNAMIC_PAYLOAD for such paths.
            return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        visiting.add(key)
        record_names = {param.name}
        use_kind = _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        try:
            statements = list(self._walk_statements(func.body))
            for index, stmt in enumerate(statements):
                alias_name, source_name = self._except_binding_alias_pair(stmt)
                if alias_name is not None and source_name in record_names:
                    record_names.add(alias_name)
                    continue
                if isinstance(stmt, HirAssign):
                    target = stmt.target
                    if isinstance(target, HirNameRef) and target.name in record_names:
                        return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if isinstance(stmt, HirVarDecl) and stmt.name in record_names:
                    return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if self._stmt_is_exception_record_view_reraise(stmt, record_names):
                    use_kind = self._merge_except_binding_use_kinds(
                        use_kind,
                        _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                    )
                    continue
                if isinstance(stmt, HirRaise) and self._expr_references_names(stmt.expr, record_names):
                    return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if self._stmt_is_safe_exception_record_container_view_literal(
                    stmt,
                    record_names,
                    statements[index + 1:],
                ):
                    use_kind = self._merge_except_binding_use_kinds(
                        use_kind,
                        _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                    )
                    continue
                for stmt_expr in self._stmt_expressions(stmt):
                    expr_use_kind = self._expr_exception_record_param_use_kind(
                        record_names,
                        stmt_expr,
                        visiting=visiting,
                    )
                    if expr_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                        return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
                    use_kind = self._merge_except_binding_use_kinds(use_kind, expr_use_kind)
            return use_kind
        finally:
            visiting.remove(key)

    def _stmt_is_safe_exception_record_container_view_literal(
        self,
        stmt,
        record_names: set[str],
        remaining_statements,
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        if not (
            isinstance(stmt, HirVarDecl)
            and not stmt.is_global
            and not stmt.is_nonlocal
            and stmt.initializer is not None
            and self._expr_is_exception_record_container_aggregate_literal(stmt.initializer, record_names)
        ):
            return False
        local_name = stmt.name
        for later in remaining_statements:
            if self._stmt_redefines_name(later, local_name):
                return False
            if self._except_binding_container_literal_alias_name(later, {local_name}) is not None:
                continue
            for expr in self._stmt_expressions(later):
                if (
                    self._expr_references_names(expr, {local_name})
                    and not self._expr_references_exception_record_container_only_as_safe_view(
                        expr,
                        local_name,
                        payload_field_allowed=payload_field_allowed,
                        direct_container_payload_field_allowed=direct_container_payload_field_allowed,
                    )
                ):
                    return False
        return True

    def _expr_references_exception_record_container_only_as_safe_view(
        self,
        expr,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        if not isinstance(expr, HirExpression):
            return True
        if not self._expr_references_names(expr, {local_name}):
            return True
        if self._expr_is_safe_exception_record_container_view(
            expr,
            local_name,
            payload_field_allowed=payload_field_allowed,
            direct_container_payload_field_allowed=direct_container_payload_field_allowed,
        ):
            return True

        children = [
            child for child in direct_hir_children(expr)
            if isinstance(child, HirExpression)
        ]
        if not children:
            return False
        return all(
            self._expr_references_exception_record_container_only_as_safe_view(
                child,
                local_name,
                payload_field_allowed=payload_field_allowed,
                direct_container_payload_field_allowed=direct_container_payload_field_allowed,
            )
            for child in children
        )

    def _expr_is_safe_exception_record_container_view(
        self,
        expr,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        if (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "len"
            and len(expr.args) == 1
            and not expr.kwargs
            and not getattr(expr, "kw_unpack_args", None)
        ):
            arg = expr.args[0]
            return (
                isinstance(arg, HirNameRef)
                and arg.name == local_name
            ) or self._expr_is_safe_exception_record_container_message_view(arg, local_name)
        if isinstance(expr, HirCall):
            return self._expr_is_safe_exception_record_container_view_call(
                expr,
                local_name,
                payload_field_allowed=payload_field_allowed,
            )
        if payload_field_allowed and self._expr_is_exception_record_container_payload_view(expr, local_name):
            return True
        if (
            direct_container_payload_field_allowed
            and self._expr_is_direct_exception_record_container_payload_field(expr, local_name)
        ):
            return True
        if payload_field_allowed and self._expr_is_exception_record_container_type_guard_view(expr, local_name):
            return True
        return self._expr_is_safe_exception_record_container_field_view(expr, local_name)

    def _expr_is_direct_exception_record_container_payload_field(self, expr, local_name: str) -> bool:
        return (
            isinstance(expr, HirUnsafeCastExpr)
            and self._expr_is_exception_record_container_payload_view(expr.value, local_name)
        )

    def _expr_is_safe_exception_record_container_view_call(
        self,
        expr: HirCall,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
    ) -> bool:
        if getattr(expr, "kw_unpack_args", None) or getattr(expr, "_runtime_kwarg_sources", None):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        for resolved in targets:
            if not self._exception_record_container_view_call_target_is_safe(
                expr,
                resolved,
                local_name,
                payload_field_allowed=payload_field_allowed,
            ):
                return False
        return True
