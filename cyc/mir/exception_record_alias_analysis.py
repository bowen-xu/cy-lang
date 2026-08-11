"""分析 exception record view 的名称与容器别名。"""

from __future__ import annotations

from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirIf,
    HirMatch,
    HirNameRef,
    HirParam,
    HirRefType,
    HirStatement,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVarDecl,
)
from cyc.hir.type_nodes import HirType
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_catch_binding_contract import ExceptionRecordAliasState
from cyc.mir.exception_contract import ExceptBindingUseKind

__all__: list[str] = ["ExceptionRecordAliasAnalysisMixin"]


class ExceptionRecordAliasAnalysisMixin:
    """组合 record view 的名称绑定、别名闭包与安全控制流分析。"""

    def _exception_record_param_payload_uses_match_type_guard(
        self: ExceptionAnalysisHost,
        func: HirFunction,
        param: HirParam,
        guarded_classes: set[str],
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
        if not self._is_exception_record_type(
            param.type_annotation or param.resolved_type
        ):
            return False
        key = (id(func), param.name, tuple(sorted(guarded_classes)))
        if key in visiting:
            return True
        visiting.add(key)
        try:
            aliases = self._except_binding_alias_closure(param.name, func.body)
            record_names = {param.name, *aliases}
            ok, _has_payload, _terminates = (
                self._statements_payload_field_uses_are_type_guarded(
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

    def _expr_is_exception_record_name(
        self: ExceptionAnalysisHost, expr: HirExpression | None, record_names: set[str]
    ) -> bool:
        return isinstance(expr, HirNameRef) and expr.name in record_names

    def _expr_is_exception_record_view_expr(
        self: ExceptionAnalysisHost,
        expr: HirExpression | None,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool:
        if self._expr_is_exception_record_name(expr, record_names):
            return True
        source_name = self._exception_record_identity_call_source_name(expr)
        if source_name in record_names:
            return True
        return bool(container_names) and any(
            self._expr_is_exception_record_container_literal_index_path(
                expr, container_name
            )
            for container_name in container_names
        )

    def _hir_type_user_exception_class_name(
        self: ExceptionAnalysisHost, typ: HirType | None
    ) -> str | None:
        if isinstance(typ, (HirRefType, HirCrefType)):
            return self._hir_type_user_exception_class_name(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields:
            return typ.name
        return None

    def _except_binding_use_kind(
        self: ExceptionAnalysisHost,
        name: str,
        body: list[HirStatement],
        caught_name: str | None = None,
        thrown_names: set[str] | None = None,
    ) -> ExceptBindingUseKind:
        payload_field_allowed = self._zero_cost_payload_field_allowed_for_catch_binding(
            caught_name, name, body, thrown_names
        )
        record_view_aliases, ignored_invalid_aliases = (
            self._except_binding_record_view_alias_info(
                name,
                body,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=True,
            )
        )
        use_kind = ExceptBindingUseKind.UNUSED
        statements = list(self._walk_statements(body))
        record_view_container_names: set[str] = set()
        for index, stmt in enumerate(statements):
            for container_name in tuple(record_view_container_names):
                if self._stmt_redefines_name(stmt, container_name):
                    record_view_container_names.discard(container_name)
            if self._stmt_is_except_binding_current_reraise(
                stmt, name, record_view_aliases
            ):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                )
                continue
            if self._stmt_is_except_binding_record_view_alias_binding(
                stmt, name, record_view_aliases
            ):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                )
                continue
            if self._stmt_is_record_view_container_alias_binding(
                stmt, record_view_aliases, record_view_container_names
            ):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                )
                continue
            if self._stmt_is_ignored_invalid_record_view_alias_binding(
                stmt, {name, *record_view_aliases}, ignored_invalid_aliases
            ):
                continue
            if isinstance(
                stmt, HirVarDecl
            ) and self._stmt_is_safe_exception_record_container_view_literal(
                stmt,
                {name, *record_view_aliases},
                statements[index + 1 :],
                payload_field_allowed=payload_field_allowed,
                direct_container_payload_field_allowed=True,
            ):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                )
                record_view_container_names.add(stmt.name)
                continue
            if self._stmt_is_record_view_alias_safe_control_flow(
                stmt,
                name,
                record_view_aliases,
                ignored_invalid_aliases,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=True,
            ):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                )
                continue
            for expr in self._stmt_expressions(stmt):
                if self._expr_references_names(expr, ignored_invalid_aliases):
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                expr_use_kind = self._expr_except_binding_use_kind(
                    name, expr, record_view_aliases
                )
                if expr_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                use_kind = self._merge_except_binding_use_kinds(use_kind, expr_use_kind)
        return use_kind

    def _except_binding_record_view_alias_info(
        self: ExceptionAnalysisHost,
        name: str,
        body: list[HirStatement],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> tuple[set[str], set[str]]:
        alias_sources, invalid_aliases = self._except_binding_record_view_alias_sources(
            name, body
        )
        aliases: set[str] = set()
        while True:
            changed = False
            for alias, source in alias_sources.items():
                if alias == name or alias in aliases:
                    continue
                if source != name and source not in aliases:
                    continue
                aliases.add(alias)
                changed = True
            if not changed:
                return (
                    (aliases, invalid_aliases)
                    if self._except_binding_aliases_are_record_view_only(
                        name,
                        aliases,
                        invalid_aliases,
                        body,
                        payload_field_allowed=payload_field_allowed,
                        direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
                    )
                    else (set(), aliases | invalid_aliases)
                )

    def _except_binding_record_view_alias_sources(
        self: ExceptionAnalysisHost, name: str, body: list[HirStatement]
    ) -> tuple[dict[str, str], set[str]]:
        state = ExceptionRecordAliasState(record_names={name})
        sources = state.sources
        invalid = state.invalid_aliases
        known_names = state.record_names
        container_names = state.container_names
        for stmt in self._walk_statements(body):
            for container_name in tuple(container_names):
                if self._stmt_redefines_name(stmt, container_name):
                    container_names.discard(container_name)
            if (
                isinstance(stmt, HirVarDecl)
                and (not stmt.is_global)
                and (not stmt.is_nonlocal)
                and (stmt.initializer is not None)
                and self._expr_is_exception_record_container_aggregate_literal(
                    stmt.initializer, known_names
                )
            ):
                container_names.add(stmt.name)
                continue
            alias_name, source_name = self._except_binding_alias_pair(stmt)
            if alias_name is None or source_name is None:
                alias_name = self._except_binding_container_literal_alias_name(
                    stmt, container_names
                )
                source_name = name if alias_name is not None else None
            if alias_name is None or source_name is None:
                continue
            if source_name not in known_names:
                continue
            if alias_name in sources:
                sources[alias_name] = source_name
                known_names.add(alias_name)
                continue
            sources[alias_name] = source_name
            known_names.add(alias_name)
        for alias_name in invalid:
            _ = sources.pop(alias_name, None)
        return (sources, invalid)

    def _except_binding_container_literal_alias_name(
        self: ExceptionAnalysisHost, stmt: HirStatement, container_names: set[str]
    ) -> str | None:
        if not container_names:
            return None
        if (
            isinstance(stmt, HirVarDecl)
            and (not stmt.is_global)
            and (not stmt.is_nonlocal)
            and (stmt.initializer is not None)
            and any(
                self._expr_is_exception_record_container_literal_index_path(
                    stmt.initializer, container_name
                )
                for container_name in container_names
            )
        ):
            return stmt.name
        if (
            isinstance(stmt, HirAssign)
            and isinstance(stmt.target, HirNameRef)
            and any(
                self._expr_is_exception_record_container_literal_index_path(
                    stmt.value, container_name
                )
                for container_name in container_names
            )
        ):
            return stmt.target.name
        return None

    def _except_binding_aliases_are_record_view_only(
        self: ExceptionAnalysisHost,
        name: str,
        aliases: set[str],
        invalid_aliases: set[str],
        body: list[HirStatement],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> bool:
        record_view_names = {name, *aliases}
        allowed_use_kinds = {
            ExceptBindingUseKind.UNUSED,
            ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }
        if payload_field_allowed:
            allowed_use_kinds.add(ExceptBindingUseKind.PAYLOAD_FIELD)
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
            if self._stmt_is_record_view_container_alias_binding(
                stmt, aliases, container_names
            ):
                continue
            if self._stmt_is_ignored_invalid_record_view_alias_binding(
                stmt, record_view_names, invalid_aliases
            ):
                continue
            if isinstance(
                stmt, HirVarDecl
            ) and self._stmt_is_safe_exception_record_container_view_literal(
                stmt,
                record_view_names,
                statements[index + 1 :],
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
                    and use_kind is ExceptBindingUseKind.PAYLOAD_FIELD
                    and self._expr_is_direct_exception_record_alias_payload_field(
                        expr, aliases
                    )
                ):
                    continue
                if use_kind not in allowed_use_kinds:
                    return False
        return True

    def _stmt_is_record_view_alias_safe_control_flow(
        self: ExceptionAnalysisHost,
        stmt: HirStatement,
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
        if (
            self._expr_except_binding_use_kind(name, stmt.cond, aliases)
            is ExceptBindingUseKind.DYNAMIC_PAYLOAD
        ):
            return False
        branch_bodies = [stmt.then_body]
        for cond, body in stmt.elif_clauses:
            if (
                self._expr_except_binding_use_kind(name, cond, aliases)
                is ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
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
        self: ExceptionAnalysisHost,
        stmt: HirMatch,
        name: str,
        aliases: set[str],
        invalid_aliases: set[str],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> bool:
        if (
            self._expr_except_binding_use_kind(name, stmt.subject, aliases)
            is ExceptBindingUseKind.DYNAMIC_PAYLOAD
        ):
            return False
        branch_bodies: list[list[HirStatement]] = []
        for case in stmt.cases:
            if case.kind not in {"wildcard", "literal"} or case.bind_name is not None:
                return False
            if (
                case.pattern_expr is not None
                and self._expr_except_binding_use_kind(name, case.pattern_expr, aliases)
                is ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return False
            if (
                case.guard is not None
                and self._expr_except_binding_use_kind(name, case.guard, aliases)
                is ExceptBindingUseKind.DYNAMIC_PAYLOAD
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

    def _expr_is_direct_exception_record_alias_payload_field(
        self: ExceptionAnalysisHost, expr: HirExpression | None, aliases: set[str]
    ) -> bool:
        if isinstance(expr, HirUnsafeCastExpr):
            return self._expr_is_direct_exception_record_alias_payload_field(
                expr.value, aliases
            )
        return (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and (expr.obj.name in aliases)
            and (expr.name == "payload")
        )

    def _stmt_is_except_binding_record_view_alias_binding(
        self: ExceptionAnalysisHost, stmt: HirStatement, name: str, aliases: set[str]
    ) -> bool:
        alias_name = self._except_binding_alias_name_from(stmt, {name, *aliases})
        return alias_name in aliases

    def _except_binding_alias_name_from(
        self: ExceptionAnalysisHost, stmt: HirStatement, names: set[str]
    ) -> str | None:
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        if source_name in names:
            return alias_name
        return None

    def _stmt_is_record_view_alias_binding(
        self: ExceptionAnalysisHost, stmt: HirStatement, names: set[str]
    ) -> bool:
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        return alias_name in names and source_name in names

    def _stmt_is_record_view_container_alias_binding(
        self: ExceptionAnalysisHost,
        stmt: HirStatement,
        aliases: set[str],
        container_names: set[str],
    ) -> bool:
        alias_name = self._except_binding_container_literal_alias_name(
            stmt, container_names
        )
        return alias_name in aliases

    def _stmt_is_ignored_invalid_record_view_alias_binding(
        self: ExceptionAnalysisHost,
        stmt: HirStatement,
        record_view_names: set[str],
        invalid_aliases: set[str],
    ) -> bool:
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        return alias_name in invalid_aliases and source_name in record_view_names

    def _except_binding_alias_pair(
        self: ExceptionAnalysisHost, stmt: HirStatement
    ) -> tuple[str | None, str | None]:
        if (
            isinstance(stmt, HirVarDecl)
            and (not stmt.is_global)
            and (not stmt.is_nonlocal)
        ):
            if isinstance(stmt.initializer, HirNameRef):
                return (stmt.name, stmt.initializer.name)
            source_name = self._exception_record_identity_call_source_name(
                stmt.initializer
            )
            if source_name is not None:
                return (stmt.name, source_name)
        if isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            if isinstance(stmt.value, HirNameRef):
                return (stmt.target.name, stmt.value.name)
            source_name = self._exception_record_identity_call_source_name(stmt.value)
            if source_name is not None:
                return (stmt.target.name, source_name)
        return (None, None)

    def _exception_record_identity_call_source_name(
        self: ExceptionAnalysisHost,
        expr: HirExpression | None,
        visiting: set[tuple[int, str]] | None = None,
    ) -> str | None:
        if not isinstance(expr, HirCall):
            return None
        if expr.kw_unpack_args or expr.runtime_kwarg_sources:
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
                expr, resolved, visiting=visiting
            )
            if candidate is None:
                return None
            if source_name is None:
                source_name = candidate
            elif source_name != candidate:
                return None
        return source_name
