"""Exception lowering 的 catch_binding_analysis 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirBreak,
    HirContinue,
    HirIf,
    HirMatch,
    HirRaise,
    HirReturn,
    HirVarDecl,
)
from cyc.mir.exception_contract import ExceptBindingUseKind

class _ExceptionLoweringCatchBindingAnalysis01:
    """封装 catch_binding_analysis 相关的 zero-cost EH 行为。"""

    def _zero_cost_payload_field_has_unique_user_exception(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        if self._thrown_names_have_unknown_user_payload(caught_name, thrown_names):
            return False
        matching_user_exceptions = [
            exact_name
            for exact_name in (thrown_names or set())
            if exact_name in getattr(self, "_class_fields", {})
            and self._exception_class_matches(exact_name, caught_name)
        ]
        return len(matching_user_exceptions) <= 1

    def _except_binding_payload_field_uses_are_type_guarded(
        self,
        name: str,
        body,
        thrown_names: set[str] | None,
    ) -> bool:
        if self._thrown_names_have_unknown_user_payload(None, thrown_names):
            return False
        aliases = self._except_binding_alias_closure(name, body)
        record_names = {name, *aliases}
        ok, _has_payload, _terminates = self._statements_payload_field_uses_are_type_guarded(
            body,
            name,
            aliases,
            record_names,
            container_names=set(),
            guarded_classes=set(),
        )
        return ok

    def _except_binding_alias_closure(self, name: str, body) -> set[str]:
        alias_sources, _invalid_aliases = self._except_binding_record_view_alias_sources(name, body)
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

    def _statements_payload_field_uses_are_type_guarded(
        self,
        statements,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        has_payload = False
        for stmt in statements:
            ok, stmt_has_payload, stmt_terminates = self._stmt_payload_field_uses_are_type_guarded(
                stmt,
                name,
                aliases,
                record_names,
                container_names,
                guarded_classes,
            )
            if not ok:
                return False, has_payload or stmt_has_payload, False
            has_payload = has_payload or stmt_has_payload
            if stmt_terminates:
                return True, has_payload, True
        return True, has_payload, False

    def _stmt_payload_field_uses_are_type_guarded(
        self,
        stmt,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        if self._stmt_is_record_view_alias_binding(stmt, record_names):
            return True, False, False
        if self._stmt_is_record_view_container_alias_binding(stmt, record_names, container_names):
            return True, False, False
        if (
            isinstance(stmt, HirVarDecl)
            and not stmt.is_global
            and not stmt.is_nonlocal
            and stmt.initializer is not None
            and self._expr_is_exception_record_container_aggregate_literal(stmt.initializer, record_names)
        ):
            container_names.add(stmt.name)
            return True, False, False
        for container_name in tuple(container_names):
            if self._stmt_redefines_name(stmt, container_name):
                return False, False, False
        if isinstance(stmt, HirIf):
            return self._if_payload_field_uses_are_type_guarded(
                stmt,
                name,
                aliases,
                record_names,
                container_names,
                guarded_classes,
            )
        if isinstance(stmt, HirMatch):
            return self._match_payload_field_uses_are_type_guarded(
                stmt,
                name,
                aliases,
                record_names,
                container_names,
                guarded_classes,
            )
        if self._stmt_is_exception_record_view_reraise(stmt, record_names, container_names):
            return True, False, True

        has_payload = False
        for expr in self._stmt_expressions(stmt):
            use_kind = self._expr_except_binding_use_kind(name, expr, aliases)
            container_call_use_kind = self._expr_exception_record_container_view_call_use_kind(
                container_names,
                expr,
            )
            if use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return False, True, False
            if container_call_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return False, True, False
            if self._expr_is_record_payload_none_check(
                record_names,
                expr,
                container_names=container_names,
            ):
                continue
            has_payload_field = (
                use_kind is ExceptBindingUseKind.PAYLOAD_FIELD
                or container_call_use_kind is ExceptBindingUseKind.PAYLOAD_FIELD
                or self._expr_contains_record_payload_field(
                    expr,
                    record_names,
                    container_names=container_names,
                )
            )
            if has_payload_field:
                if not guarded_classes:
                    return False, True, False
                if not self._expr_payload_field_uses_match_type_guard(
                    expr,
                    record_names,
                    guarded_classes,
                    container_names=container_names,
                ):
                    return False, True, False
                has_payload = True
        terminates = isinstance(stmt, (HirReturn, HirRaise, HirBreak, HirContinue))
        return True, has_payload, terminates

    def _stmt_is_exception_record_view_reraise(
        self,
        stmt,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool:
        return (
            isinstance(stmt, HirRaise)
            and self._expr_is_exception_record_view_expr(stmt.expr, record_names, container_names)
        )

    def _if_payload_field_uses_are_type_guarded(
        self,
        stmt: HirIf,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        branch_results: list[tuple[bool, bool, bool]] = []
        then_guards = guarded_classes | self._expr_exception_record_type_guard_classes(
            stmt.cond,
            record_names,
            container_names=container_names,
        )
        if self._expr_except_binding_use_kind(name, stmt.cond, aliases) is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
            return False, False, False
        branch_results.append(
            self._statements_payload_field_uses_are_type_guarded(
                stmt.then_body,
                name,
                aliases,
                record_names,
                set(container_names),
                then_guards,
            )
        )
        for cond, body in stmt.elif_clauses:
            elif_guards = guarded_classes | self._expr_exception_record_type_guard_classes(
                cond,
                record_names,
                container_names=container_names,
            )
            if self._expr_except_binding_use_kind(name, cond, aliases) is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return False, False, False
            branch_results.append(
                self._statements_payload_field_uses_are_type_guarded(
                    body,
                    name,
                    aliases,
                    record_names,
                    set(container_names),
                    elif_guards,
                )
            )
        branch_results.append(
            self._statements_payload_field_uses_are_type_guarded(
                stmt.else_body or [],
                name,
                aliases,
                record_names,
                set(container_names),
                guarded_classes,
            )
        )
        has_payload = any(result[1] for result in branch_results)
        if any(not result[0] for result in branch_results):
            return False, has_payload, False
        for ok, branch_has_payload, branch_terminates in branch_results:
            if ok and branch_has_payload and not branch_terminates:
                return False, has_payload, False
        all_terminate = bool(stmt.else_body) and all(result[2] for result in branch_results)
        return True, has_payload, all_terminate
