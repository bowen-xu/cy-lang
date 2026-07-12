"""Exception lowering 的 catch_binding_analysis 职责分片 4。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAssign,
    HirAttr,
    HirCall,
    HirIf,
    HirMatch,
    HirNameRef,
    HirUnsafeCastExpr,
    HirVarDecl,
    _ExceptBindingUseKind,
)

class _ExceptionLoweringCatchBindingAnalysis04:
    """封装 catch_binding_analysis 相关的 zero-cost EH 行为。"""

    def _except_binding_aliases_are_record_view_only(
        self,
        name: str,
        aliases: set[str],
        invalid_aliases: set[str],
        body,
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> bool:
        record_view_names = {name, *aliases}
        allowed_use_kinds = {
            _ExceptBindingUseKind.UNUSED,
            _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }
        if payload_field_allowed:
            allowed_use_kinds.add(_ExceptBindingUseKind.PAYLOAD_FIELD)
        statements = list(self._walk_statements(body))
        container_names: set[str] = set()
        for index, stmt in enumerate(statements):
            for container_name in tuple(container_names):
                if self._stmt_redefines_name(stmt, container_name):
                    container_names.discard(container_name)
            if self._stmt_is_except_binding_current_reraise(stmt, name, aliases):
                continue
            if self._stmt_is_record_view_alias_binding(stmt, record_view_names):
                continue
            if self._stmt_is_record_view_container_alias_binding(stmt, aliases, container_names):
                continue
            if self._stmt_is_ignored_invalid_record_view_alias_binding(stmt, record_view_names, invalid_aliases):
                continue
            if self._stmt_is_safe_exception_record_container_view_literal(
                stmt,
                record_view_names,
                statements[index + 1:],
                payload_field_allowed=payload_field_allowed,
                direct_container_payload_field_allowed=True,
            ):
                container_names.add(stmt.name)
                continue
            if self._stmt_is_record_view_alias_safe_control_flow(
                stmt,
                name,
                aliases,
                invalid_aliases,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
            ):
                continue
            for alias in aliases:
                if self._stmt_redefines_name(stmt, alias):
                    return False
            for expr in self._stmt_expressions(stmt):
                if self._expr_references_names(expr, invalid_aliases):
                    return False
                use_kind = self._expr_except_binding_use_kind(name, expr, aliases)
                if (
                    direct_alias_payload_field_allowed
                    and use_kind is _ExceptBindingUseKind.PAYLOAD_FIELD
                    and self._expr_is_direct_exception_record_alias_payload_field(expr, aliases)
                ):
                    continue
                if use_kind not in allowed_use_kinds:
                    return False
        return True

    def _stmt_is_record_view_alias_safe_control_flow(
        self,
        stmt,
        name: str,
        aliases: set[str],
        invalid_aliases: set[str],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> bool:
        if isinstance(stmt, HirMatch):
            return self._match_is_record_view_alias_safe_control_flow(
                stmt,
                name,
                aliases,
                invalid_aliases,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
            )
        if not isinstance(stmt, HirIf):
            return False
        record_view_names = {name, *aliases}
        if self._expr_except_binding_use_kind(name, stmt.cond, aliases) is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
            return False
        branch_bodies = [stmt.then_body]
        for cond, body in stmt.elif_clauses:
            if self._expr_except_binding_use_kind(name, cond, aliases) is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return False
            branch_bodies.append(body)
        branch_bodies.append(stmt.else_body or [])
        return all(
            self._except_binding_aliases_are_record_view_only(
                name,
                aliases,
                invalid_aliases,
                body,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
            )
            for body in branch_bodies
        )

    def _match_is_record_view_alias_safe_control_flow(
        self,
        stmt: HirMatch,
        name: str,
        aliases: set[str],
        invalid_aliases: set[str],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> bool:
        if self._expr_except_binding_use_kind(name, stmt.subject, aliases) is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
            return False
        branch_bodies = []
        for case in stmt.cases:
            if case.kind not in {"wildcard", "literal"} or case.bind_name is not None:
                return False
            if (
                case.pattern_expr is not None
                and self._expr_except_binding_use_kind(name, case.pattern_expr, aliases)
                is _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return False
            if (
                case.guard is not None
                and self._expr_except_binding_use_kind(name, case.guard, aliases)
                is _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return False
            branch_bodies.append(case.body)
        if not branch_bodies:
            return False
        return all(
            self._except_binding_aliases_are_record_view_only(
                name,
                aliases,
                invalid_aliases,
                body,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
            )
            for body in branch_bodies
        )

    def _expr_is_direct_exception_record_alias_payload_field(self, expr, aliases: set[str]) -> bool:
        if isinstance(expr, HirUnsafeCastExpr):
            return self._expr_is_direct_exception_record_alias_payload_field(expr.value, aliases)
        return (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and expr.obj.name in aliases
            and expr.name == "payload"
        )

    def _stmt_is_except_binding_record_view_alias_binding(
        self,
        stmt,
        name: str,
        aliases: set[str],
    ) -> bool:
        alias_name = self._except_binding_alias_name_from(stmt, {name, *aliases})
        return alias_name in aliases

    def _except_binding_alias_name_from(self, stmt, names: set[str]) -> str | None:
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        if source_name in names:
            return alias_name
        return None

    def _stmt_is_record_view_alias_binding(self, stmt, names: set[str]) -> bool:
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        return alias_name in names and source_name in names

    def _stmt_is_record_view_container_alias_binding(
        self,
        stmt,
        aliases: set[str],
        container_names: set[str],
    ) -> bool:
        alias_name = self._except_binding_container_literal_alias_name(stmt, container_names)
        return alias_name in aliases

    def _stmt_is_ignored_invalid_record_view_alias_binding(
        self,
        stmt,
        record_view_names: set[str],
        invalid_aliases: set[str],
    ) -> bool:
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        return alias_name in invalid_aliases and source_name in record_view_names

    def _except_binding_alias_pair(self, stmt) -> tuple[str | None, str | None]:
        if (
            isinstance(stmt, HirVarDecl)
            and not stmt.is_global
            and not stmt.is_nonlocal
        ):
            if isinstance(stmt.initializer, HirNameRef):
                return stmt.name, stmt.initializer.name
            source_name = self._exception_record_identity_call_source_name(stmt.initializer)
            if source_name is not None:
                return stmt.name, source_name
        if (
            isinstance(stmt, HirAssign)
            and isinstance(stmt.target, HirNameRef)
        ):
            if isinstance(stmt.value, HirNameRef):
                return stmt.target.name, stmt.value.name
            source_name = self._exception_record_identity_call_source_name(stmt.value)
            if source_name is not None:
                return stmt.target.name, source_name
        return None, None

    def _exception_record_identity_call_source_name(
        self,
        expr,
        visiting: set[tuple[int, str]] | None = None,
    ) -> str | None:
        if not isinstance(expr, HirCall):
            return None
        if getattr(expr, "kw_unpack_args", None) or getattr(expr, "_runtime_kwarg_sources", None):
            return None
        if len(expr.args) + len(expr.kwargs or {}) != 1:
            return None
        if visiting is None:
            visiting = set()
        targets = self._call_target_functions(expr)
        if not targets:
            return None

        source_name: str | None = None
        for resolved in targets:
            candidate = self._exception_record_identity_call_target_source_name(
                expr,
                resolved,
                visiting=visiting,
            )
            if candidate is None:
                return None
            if source_name is None:
                source_name = candidate
            elif source_name != candidate:
                return None
        return source_name
