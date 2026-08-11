"""判断 exception catch binding 是否满足 zero-cost payload 策略。"""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
from cyc.hir.nodes import (
    HirBinOp,
    HirBreak,
    HirCall,
    HirContinue,
    HirExpression,
    HirFunction,
    HirIf,
    HirIsinstance,
    HirMatch,
    HirNameRef,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTypeExpr,
    HirUnsafeCastExpr,
    HirVarDecl,
)
from cyc.hir.traversal import direct_hir_children
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_contract import ExceptBindingUseKind

__all__: list[str] = ["ExceptionCatchBindingPolicyMixin"]


class ExceptionCatchBindingPolicyMixin:
    """组合 catch binding 的类型保护与 payload 使用策略。"""

    def _zero_cost_payload_field_has_unique_user_exception(
        self: ExceptionAnalysisHost,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        if self._thrown_names_have_unknown_user_payload(caught_name, thrown_names):
            return False
        matching_user_exceptions = [
            exact_name
            for exact_name in thrown_names or set()
            if exact_name in self._class_fields
            and self._exception_class_matches(exact_name, caught_name)
        ]
        return len(matching_user_exceptions) <= 1

    def _except_binding_payload_field_uses_are_type_guarded(
        self: ExceptionAnalysisHost,
        name: str,
        body: list[HirStatement],
        thrown_names: set[str] | None,
    ) -> bool:
        if self._thrown_names_have_unknown_user_payload(None, thrown_names):
            return False
        aliases = self._except_binding_alias_closure(name, body)
        record_names = {name, *aliases}
        ok, _has_payload, _terminates = (
            self._statements_payload_field_uses_are_type_guarded(
                body,
                name,
                aliases,
                record_names,
                container_names=set(),
                guarded_classes=set(),
            )
        )
        return ok

    def _except_binding_alias_closure(
        self: ExceptionAnalysisHost, name: str, body: list[HirStatement]
    ) -> set[str]:
        alias_sources, _invalid_aliases = (
            self._except_binding_record_view_alias_sources(name, body)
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

    def _statements_payload_field_uses_are_type_guarded(
        self: ExceptionAnalysisHost,
        statements: list[HirStatement],
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        has_payload = False
        for stmt in statements:
            ok, stmt_has_payload, stmt_terminates = (
                self._stmt_payload_field_uses_are_type_guarded(
                    stmt, name, aliases, record_names, container_names, guarded_classes
                )
            )
            if not ok:
                return (False, has_payload or stmt_has_payload, False)
            has_payload = has_payload or stmt_has_payload
            if stmt_terminates:
                return (True, has_payload, True)
        return (True, has_payload, False)

    def _stmt_payload_field_uses_are_type_guarded(
        self: ExceptionAnalysisHost,
        stmt: HirStatement,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        if self._stmt_is_record_view_alias_binding(stmt, record_names):
            return (True, False, False)
        if self._stmt_is_record_view_container_alias_binding(
            stmt, record_names, container_names
        ):
            return (True, False, False)
        if (
            isinstance(stmt, HirVarDecl)
            and (not stmt.is_global)
            and (not stmt.is_nonlocal)
            and (stmt.initializer is not None)
            and self._expr_is_exception_record_container_aggregate_literal(
                stmt.initializer, record_names
            )
        ):
            container_names.add(stmt.name)
            return (True, False, False)
        for container_name in tuple(container_names):
            if self._stmt_redefines_name(stmt, container_name):
                return (False, False, False)
        if isinstance(stmt, HirIf):
            return self._if_payload_field_uses_are_type_guarded(
                stmt, name, aliases, record_names, container_names, guarded_classes
            )
        if isinstance(stmt, HirMatch):
            return self._match_payload_field_uses_are_type_guarded(
                stmt, name, aliases, record_names, container_names, guarded_classes
            )
        if self._stmt_is_exception_record_view_reraise(
            stmt, record_names, container_names
        ):
            return (True, False, True)
        has_payload = False
        for expr in self._stmt_expressions(stmt):
            use_kind = self._expr_except_binding_use_kind(name, expr, aliases)
            container_call_use_kind = (
                self._expr_exception_record_container_view_call_use_kind(
                    container_names, expr
                )
            )
            if use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return (False, True, False)
            if container_call_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return (False, True, False)
            if self._expr_is_record_payload_none_check(
                record_names, expr, container_names=container_names
            ):
                continue
            has_payload_field = (
                use_kind is ExceptBindingUseKind.PAYLOAD_FIELD
                or container_call_use_kind is ExceptBindingUseKind.PAYLOAD_FIELD
                or self._expr_contains_record_payload_field(
                    expr, record_names, container_names=container_names
                )
            )
            if has_payload_field:
                if not guarded_classes:
                    return (False, True, False)
                if not self._expr_payload_field_uses_match_type_guard(
                    expr, record_names, guarded_classes, container_names=container_names
                ):
                    return (False, True, False)
                has_payload = True
        terminates = isinstance(stmt, (HirReturn, HirRaise, HirBreak, HirContinue))
        return (True, has_payload, terminates)

    def _stmt_is_exception_record_view_reraise(
        self: ExceptionAnalysisHost,
        stmt: HirStatement,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool:
        return isinstance(stmt, HirRaise) and self._expr_is_exception_record_view_expr(
            stmt.expr, record_names, container_names
        )

    def _if_payload_field_uses_are_type_guarded(
        self: ExceptionAnalysisHost,
        stmt: HirIf,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        branch_results: list[tuple[bool, bool, bool]] = []
        then_guards = guarded_classes | self._expr_exception_record_type_guard_classes(
            stmt.cond, record_names, container_names=container_names
        )
        if (
            self._expr_except_binding_use_kind(name, stmt.cond, aliases)
            is ExceptBindingUseKind.DYNAMIC_PAYLOAD
        ):
            return (False, False, False)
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
            elif_guards = (
                guarded_classes
                | self._expr_exception_record_type_guard_classes(
                    cond, record_names, container_names=container_names
                )
            )
            if (
                self._expr_except_binding_use_kind(name, cond, aliases)
                is ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return (False, False, False)
            branch_results.append(
                self._statements_payload_field_uses_are_type_guarded(
                    body, name, aliases, record_names, set(container_names), elif_guards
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
            return (False, has_payload, False)
        for ok, branch_has_payload, branch_terminates in branch_results:
            if ok and branch_has_payload and (not branch_terminates):
                return (False, has_payload, False)
        all_terminate = bool(stmt.else_body) and all(
            result[2] for result in branch_results
        )
        return (True, has_payload, all_terminate)

    def _match_payload_field_uses_are_type_guarded(
        self: ExceptionAnalysisHost,
        stmt: HirMatch,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        if (
            self._expr_except_binding_use_kind(name, stmt.subject, aliases)
            is ExceptBindingUseKind.DYNAMIC_PAYLOAD
        ):
            return (False, False, False)
        branch_results: list[tuple[bool, bool, bool]] = []
        has_guard = False
        has_unguarded_wildcard = False
        for case in stmt.cases:
            if case.kind not in {"wildcard", "literal"} or case.bind_name is not None:
                return (False, False, False)
            if (
                case.pattern_expr is not None
                and self._expr_except_binding_use_kind(name, case.pattern_expr, aliases)
                is ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return (False, False, False)
            case_guards = set(guarded_classes)
            if case.guard is not None:
                has_guard = True
                if (
                    self._expr_except_binding_use_kind(name, case.guard, aliases)
                    is ExceptBindingUseKind.DYNAMIC_PAYLOAD
                ):
                    return (False, False, False)
                case_guards |= self._expr_exception_record_type_guard_classes(
                    case.guard, record_names, container_names=container_names
                )
            elif case.kind == "wildcard":
                has_unguarded_wildcard = True
            branch_results.append(
                self._statements_payload_field_uses_are_type_guarded(
                    case.body,
                    name,
                    aliases,
                    record_names,
                    set(container_names),
                    case_guards,
                )
            )
        if not branch_results:
            return (True, False, False)
        has_payload = any(result[1] for result in branch_results)
        if any(not result[0] for result in branch_results):
            return (False, has_payload, False)
        for ok, branch_has_payload, branch_terminates in branch_results:
            if ok and branch_has_payload and (not branch_terminates):
                return (False, has_payload, False)
        all_terminate = (
            has_unguarded_wildcard
            and (not has_guard)
            or self._zero_cost_match_has_exhaustive_bool_literal_cases(stmt)
        ) and all(result[2] for result in branch_results)
        return (True, has_payload, all_terminate)

    def _expr_exception_record_type_guard_classes(
        self: ExceptionAnalysisHost,
        expr: HirExpression | None,
        record_names: set[str],
        *,
        container_names: set[str] | None = None,
    ) -> set[str]:
        if not isinstance(expr, HirExpression):
            return set()
        if isinstance(expr, HirIsinstance) and self._expr_is_exception_record_view_expr(
            expr.expr, record_names, container_names
        ):
            class_name = self._hir_type_user_exception_class_name(expr.type)
            return {class_name} if class_name is not None else set()
        if isinstance(expr, HirBinOp) and expr.op == "==":
            class_name = self._type_expr_equality_record_guard_class(
                expr.left, expr.right, record_names, container_names
            )
            if class_name is None:
                class_name = self._type_expr_equality_record_guard_class(
                    expr.right, expr.left, record_names, container_names
                )
            return {class_name} if class_name is not None else set()
        if isinstance(expr, HirBinOp) and expr.op == "and":
            return self._expr_exception_record_type_guard_classes(
                expr.left, record_names, container_names=container_names
            ) | self._expr_exception_record_type_guard_classes(
                expr.right, record_names, container_names=container_names
            )
        return set()

    def _type_expr_equality_record_guard_class(
        self: ExceptionAnalysisHost,
        lhs: HirExpression | None,
        rhs: HirExpression | None,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> str | None:
        if not (
            isinstance(lhs, HirTypeExpr)
            and self._expr_is_exception_record_view_expr(
                lhs.expr, record_names, container_names
            )
            and isinstance(rhs, HirTypeExpr)
            and isinstance(rhs.expr, HirNameRef)
        ):
            return None
        class_name = rhs.expr.name
        if class_name in self._class_fields:
            return class_name
        return None

    def _expr_payload_field_uses_match_type_guard(
        self: ExceptionAnalysisHost,
        expr: HirExpression | None,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None = None,
        visiting: set[tuple[int, str, tuple[str, ...]]] | None = None,
    ) -> bool:
        if not isinstance(expr, HirExpression):
            return True
        if visiting is None:
            visiting = set()
        if isinstance(expr, HirCall) and (
            self._expr_references_names(expr, record_names)
            or (
                container_names is not None
                and self._expr_references_names(expr, container_names)
            )
        ):
            return self._exception_record_call_payload_uses_match_type_guard(
                expr,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            )
        if isinstance(expr, HirUnsafeCastExpr) and self._expr_is_record_payload_attr(
            record_names, expr.value, container_names=container_names
        ):
            class_name = self._hir_type_user_exception_class_name(expr.target_type)
            return class_name in guarded_classes
        if self._expr_is_record_payload_attr(
            record_names, expr, container_names=container_names
        ):
            return False
        return all(
            self._expr_payload_field_uses_match_type_guard(
                child,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            )
            for child in direct_hir_children(expr)
            if isinstance(child, HirExpression)
        )

    def _exception_record_call_payload_uses_match_type_guard(
        self: ExceptionAnalysisHost,
        expr: HirCall,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None,
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
        if expr.kw_unpack_args or expr.runtime_kwarg_sources:
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        for resolved in targets:
            if not self._exception_record_call_target_payload_uses_match_type_guard(
                expr,
                resolved,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            ):
                return False
        return True

    def _exception_record_call_target_payload_uses_match_type_guard(
        self: ExceptionAnalysisHost,
        expr: HirCall,
        resolved: HirFunction,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None,
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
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
            if not (
                self._expr_references_names(arg, record_names)
                or (
                    container_names is not None
                    and self._expr_references_names(arg, container_names)
                )
            ):
                continue
            if not self._expr_is_exception_record_view_expr(
                arg, record_names, container_names
            ):
                return False
            param_index = index + receiver_offset
            if param_index >= len(params):
                return False
            if not self._exception_record_param_payload_uses_match_type_guard(
                resolved, params[param_index], guarded_classes, visiting=visiting
            ):
                return False
            saw_record_arg = True
        for name, arg in (expr.kwargs or {}).items():
            if not (
                self._expr_references_names(arg, record_names)
                or (
                    container_names is not None
                    and self._expr_references_names(arg, container_names)
                )
            ):
                continue
            if not self._expr_is_exception_record_view_expr(
                arg, record_names, container_names
            ):
                return False
            param = next((param for param in params if param.name == name), None)
            if param is None:
                return False
            if not self._exception_record_param_payload_uses_match_type_guard(
                resolved, param, guarded_classes, visiting=visiting
            ):
                return False
            saw_record_arg = True
        return saw_record_arg

    def _zero_cost_catch_binding_needs_dynamic_payload(
        self: ExceptionAnalysisHost,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None = None,
    ) -> bool:
        if not as_name:
            return False
        use_kind = self._except_binding_use_kind(
            as_name, body, caught_name, thrown_names
        )
        if use_kind is ExceptBindingUseKind.UNUSED:
            return False
        if self._zero_cost_catch_payload_class_name(caught_name) is not None:
            return False
        if not self._thrown_names_may_include_user_payload(caught_name, thrown_names):
            return False
        if use_kind is ExceptBindingUseKind.ZERO_COST_RECORD_VIEW:
            return False
        if use_kind is ExceptBindingUseKind.PAYLOAD_FIELD:
            return False
        return self._thrown_names_may_include_user_payload(caught_name, thrown_names)

    def _zero_cost_payload_field_allowed_for_catch_binding(
        self: ExceptionAnalysisHost,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None,
    ) -> bool:
        if self._zero_cost_payload_field_has_unique_user_exception(
            caught_name, thrown_names
        ):
            return True
        if not as_name:
            return False
        return self._except_binding_payload_field_uses_are_type_guarded(
            as_name, body, thrown_names
        )

    def _caught_name_can_match_user_exception(
        self: ExceptionAnalysisHost, caught_name: str | None
    ) -> bool:
        if caught_name is None:
            return True
        if caught_name in self._class_fields:
            return True
        return caught_name in BUILTIN_EXCEPTIONS and exception_matches(
            "Exception", caught_name
        )

    def _thrown_names_have_unknown_user_payload(
        self: ExceptionAnalysisHost,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        return (
            thrown_names is None or "BaseException" in thrown_names
        ) and self._caught_name_can_match_user_exception(caught_name)

    def _thrown_names_may_include_user_payload(
        self: ExceptionAnalysisHost,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        if self._thrown_names_have_unknown_user_payload(caught_name, thrown_names):
            return True
        return any(
            self._exception_class_matches(exact_name, caught_name)
            for exact_name in thrown_names or set()
            if exact_name in self._class_fields
        )
