"""Analyze stateless alias closures for exception record views."""

from __future__ import annotations

from dataclasses import dataclass

from cyc.hir.nodes import (
    HirIf,
    HirMatch,
    HirStatement,
    HirVarDecl,
)
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_catch_binding_contract import ExceptionRecordAliasState
from cyc.mir.exception_contract import ExceptBindingUseKind
from cyc.mir.exception_record_base_queries import ExceptionRecordBaseQueries
from cyc.mir.exception_record_flow_analyzer import ExceptionRecordFlowAnalyzer

__all__: list[str] = ["ExceptionRecordAliasQueries"]


@dataclass(slots=True)
class ExceptionRecordAliasQueries:
    """Compose alias source, control-flow, and record-view safety queries."""

    host: ExceptionAnalysisHost
    queries: ExceptionRecordBaseQueries
    flow: ExceptionRecordFlowAnalyzer

    def except_binding_alias_closure(
        self, name: str, body: list[HirStatement]
    ) -> set[str]:
        """Execute the exception record alias query "except_binding_alias_closure"."""
        alias_sources, _invalid_aliases = self.except_binding_record_view_alias_sources(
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
                return aliases

    def except_binding_use_kind(
        self, name: str, body: list[HirStatement], *, payload_field_allowed: bool
    ) -> ExceptBindingUseKind:
        """Execute the exception record alias query "except_binding_use_kind"."""
        record_view_aliases, ignored_invalid_aliases = (
            self.except_binding_record_view_alias_info(
                name,
                body,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=True,
            )
        )
        use_kind = ExceptBindingUseKind.UNUSED
        statements = list(self.host._walk_statements(body))
        record_view_container_names: set[str] = set()
        for index, stmt in enumerate(statements):
            for container_name in tuple(record_view_container_names):
                if self.flow.stmt_redefines_name(stmt, container_name):
                    record_view_container_names.discard(container_name)
            if self.queries.stmt_is_except_binding_current_reraise(
                stmt, name, record_view_aliases
            ):
                use_kind = self.queries.merge_except_binding_use_kinds(
                    use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                )
                continue
            if self.stmt_is_except_binding_record_view_alias_binding(
                stmt, name, record_view_aliases
            ):
                use_kind = self.queries.merge_except_binding_use_kinds(
                    use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                )
                continue
            if self.stmt_is_record_view_container_alias_binding(
                stmt, record_view_aliases, record_view_container_names
            ):
                use_kind = self.queries.merge_except_binding_use_kinds(
                    use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                )
                continue
            if self.stmt_is_ignored_invalid_record_view_alias_binding(
                stmt, {name, *record_view_aliases}, ignored_invalid_aliases
            ):
                continue
            if isinstance(
                stmt, HirVarDecl
            ) and self.flow.stmt_is_safe_exception_record_container_view_literal(
                stmt,
                {name, *record_view_aliases},
                statements[index + 1 :],
                payload_field_allowed=payload_field_allowed,
                direct_container_payload_field_allowed=True,
            ):
                use_kind = self.queries.merge_except_binding_use_kinds(
                    use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                )
                record_view_container_names.add(stmt.name)
                continue
            if self.stmt_is_record_view_alias_safe_control_flow(
                stmt,
                name,
                record_view_aliases,
                ignored_invalid_aliases,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=True,
            ):
                use_kind = self.queries.merge_except_binding_use_kinds(
                    use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                )
                continue
            for expr in self.host._stmt_expressions(stmt):
                if self.host._expr_references_names(expr, ignored_invalid_aliases):
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                expr_use_kind = self.flow.expr_except_binding_use_kind(
                    name, expr, record_view_aliases
                )
                if expr_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                use_kind = self.queries.merge_except_binding_use_kinds(
                    use_kind, expr_use_kind
                )
        return use_kind

    def except_binding_record_view_alias_info(
        self,
        name: str,
        body: list[HirStatement],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> tuple[set[str], set[str]]:
        """Execute the exception record alias query "except_binding_record_view_alias_info"."""
        alias_sources, invalid_aliases = self.except_binding_record_view_alias_sources(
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
                    if self.except_binding_aliases_are_record_view_only(
                        name,
                        aliases,
                        invalid_aliases,
                        body,
                        payload_field_allowed=payload_field_allowed,
                        direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
                    )
                    else (set(), aliases | invalid_aliases)
                )

    def except_binding_record_view_alias_sources(
        self, name: str, body: list[HirStatement]
    ) -> tuple[dict[str, str], set[str]]:
        """Execute the exception record alias query "except_binding_record_view_alias_sources"."""
        state = ExceptionRecordAliasState(record_names={name})
        sources = state.sources
        invalid = state.invalid_aliases
        known_names = state.record_names
        container_names = state.container_names
        for stmt in self.host._walk_statements(body):
            for container_name in tuple(container_names):
                if self.flow.stmt_redefines_name(stmt, container_name):
                    container_names.discard(container_name)
            if (
                isinstance(stmt, HirVarDecl)
                and (not stmt.is_global)
                and (not stmt.is_nonlocal)
                and (stmt.initializer is not None)
                and self.queries.expr_is_exception_record_container_aggregate_literal(
                    stmt.initializer, known_names
                )
            ):
                container_names.add(stmt.name)
                continue
            alias_name, source_name = self.flow.except_binding_alias_pair(stmt)
            if alias_name is None or source_name is None:
                alias_name = self.queries.except_binding_container_literal_alias_name(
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

    def except_binding_aliases_are_record_view_only(
        self,
        name: str,
        aliases: set[str],
        invalid_aliases: set[str],
        body: list[HirStatement],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> bool:
        """Execute the exception record alias query "except_binding_aliases_are_record_view_only"."""
        record_view_names = {name, *aliases}
        allowed_use_kinds = {
            ExceptBindingUseKind.UNUSED,
            ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }
        if payload_field_allowed:
            allowed_use_kinds.add(ExceptBindingUseKind.PAYLOAD_FIELD)
        statements = list(self.host._walk_statements(body))
        container_names: set[str] = set()
        for index, stmt in enumerate(statements):
            for container_name in tuple(container_names):
                if self.flow.stmt_redefines_name(stmt, container_name):
                    container_names.discard(container_name)
            if self.queries.stmt_is_except_binding_current_reraise(stmt, name, aliases):
                continue
            if self.stmt_is_record_view_alias_binding(stmt, record_view_names):
                continue
            if self.stmt_is_record_view_container_alias_binding(
                stmt, aliases, container_names
            ):
                continue
            if self.stmt_is_ignored_invalid_record_view_alias_binding(
                stmt, record_view_names, invalid_aliases
            ):
                continue
            if isinstance(
                stmt, HirVarDecl
            ) and self.flow.stmt_is_safe_exception_record_container_view_literal(
                stmt,
                record_view_names,
                statements[index + 1 :],
                payload_field_allowed=payload_field_allowed,
                direct_container_payload_field_allowed=True,
            ):
                container_names.add(stmt.name)
                continue
            if self.stmt_is_record_view_alias_safe_control_flow(
                stmt,
                name,
                aliases,
                invalid_aliases,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
            ):
                continue
            for alias in aliases:
                if self.flow.stmt_redefines_name(stmt, alias):
                    return False
            for expr in self.host._stmt_expressions(stmt):
                if self.host._expr_references_names(expr, invalid_aliases):
                    return False
                use_kind = self.flow.expr_except_binding_use_kind(name, expr, aliases)
                if (
                    direct_alias_payload_field_allowed
                    and use_kind is ExceptBindingUseKind.PAYLOAD_FIELD
                    and self.queries.expr_is_direct_exception_record_alias_payload_field(
                        expr, aliases
                    )
                ):
                    continue
                if use_kind not in allowed_use_kinds:
                    return False
        return True

    def stmt_is_record_view_alias_safe_control_flow(
        self,
        stmt: HirStatement,
        name: str,
        aliases: set[str],
        invalid_aliases: set[str],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> bool:
        """Execute the exception record alias query "stmt_is_record_view_alias_safe_control_flow"."""
        if isinstance(stmt, HirMatch):
            return self.match_is_record_view_alias_safe_control_flow(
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
            self.flow.expr_except_binding_use_kind(name, stmt.cond, aliases)
            is ExceptBindingUseKind.DYNAMIC_PAYLOAD
        ):
            return False
        branch_bodies = [stmt.then_body]
        for cond, body in stmt.elif_clauses:
            if (
                self.flow.expr_except_binding_use_kind(name, cond, aliases)
                is ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return False
            branch_bodies.append(body)
        branch_bodies.append(stmt.else_body or [])
        return all(
            self.except_binding_aliases_are_record_view_only(
                name,
                aliases,
                invalid_aliases,
                body,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
            )
            for body in branch_bodies
        )

    def match_is_record_view_alias_safe_control_flow(
        self,
        stmt: HirMatch,
        name: str,
        aliases: set[str],
        invalid_aliases: set[str],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> bool:
        """Execute the exception record alias query "match_is_record_view_alias_safe_control_flow"."""
        if (
            self.flow.expr_except_binding_use_kind(name, stmt.subject, aliases)
            is ExceptBindingUseKind.DYNAMIC_PAYLOAD
        ):
            return False
        branch_bodies: list[list[HirStatement]] = []
        for case in stmt.cases:
            if case.kind not in {"wildcard", "literal"} or case.bind_name is not None:
                return False
            if (
                case.pattern_expr is not None
                and self.flow.expr_except_binding_use_kind(
                    name, case.pattern_expr, aliases
                )
                is ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return False
            if (
                case.guard is not None
                and self.flow.expr_except_binding_use_kind(name, case.guard, aliases)
                is ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return False
            branch_bodies.append(case.body)
        if not branch_bodies:
            return False
        return all(
            self.except_binding_aliases_are_record_view_only(
                name,
                aliases,
                invalid_aliases,
                body,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
            )
            for body in branch_bodies
        )

    def stmt_is_except_binding_record_view_alias_binding(
        self, stmt: HirStatement, name: str, aliases: set[str]
    ) -> bool:
        """Run exception record alias query `stmt_is_except_binding_record_view_alias_binding`."""
        alias_name = self.except_binding_alias_name_from(stmt, {name, *aliases})
        return alias_name in aliases

    def except_binding_alias_name_from(
        self, stmt: HirStatement, names: set[str]
    ) -> str | None:
        """Run exception record alias query `except_binding_alias_name_from`."""
        alias_name, source_name = self.flow.except_binding_alias_pair(stmt)
        if source_name in names:
            return alias_name
        return None

    def stmt_is_record_view_alias_binding(
        self, stmt: HirStatement, names: set[str]
    ) -> bool:
        """Run exception record alias query `stmt_is_record_view_alias_binding`."""
        alias_name, source_name = self.flow.except_binding_alias_pair(stmt)
        return alias_name in names and source_name in names

    def stmt_is_record_view_container_alias_binding(
        self, stmt: HirStatement, aliases: set[str], container_names: set[str]
    ) -> bool:
        """Run exception record alias query `stmt_is_record_view_container_alias_binding`."""
        alias_name = self.queries.except_binding_container_literal_alias_name(
            stmt, container_names
        )
        return alias_name in aliases

    def stmt_is_ignored_invalid_record_view_alias_binding(
        self, stmt: HirStatement, record_view_names: set[str], invalid_aliases: set[str]
    ) -> bool:
        """Run exception record alias query `stmt_is_ignored_invalid_record_view_alias_binding`."""
        alias_name, source_name = self.flow.except_binding_alias_pair(stmt)
        return alias_name in invalid_aliases and source_name in record_view_names
