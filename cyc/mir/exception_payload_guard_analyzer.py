"""求解 catch payload field 的递归 type-guard 闭包。"""

from __future__ import annotations

from dataclasses import dataclass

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
    HirParam,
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
from cyc.mir.exception_record_alias_queries import ExceptionRecordAliasQueries
from cyc.mir.exception_record_base_queries import ExceptionRecordBaseQueries
from cyc.mir.exception_record_flow_analyzer import ExceptionRecordFlowAnalyzer

__all__: list[str] = ["ExceptionPayloadGuardAnalyzer"]


@dataclass(slots=True)
class ExceptionPayloadGuardAnalyzer:
    """封装跨调用、分支与 match 的 payload guard 递归分析。"""

    host: ExceptionAnalysisHost
    queries: ExceptionRecordBaseQueries
    flow: ExceptionRecordFlowAnalyzer
    aliases: ExceptionRecordAliasQueries

    def statements_payload_field_uses_are_type_guarded(
        self,
        statements: list[HirStatement],
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        """执行 exception payload guard 分析“statements_payload_field_uses_are_type_guarded”。"""
        has_payload = False
        for stmt in statements:
            ok, stmt_has_payload, stmt_terminates = (
                self.stmt_payload_field_uses_are_type_guarded(
                    stmt, name, aliases, record_names, container_names, guarded_classes
                )
            )
            if not ok:
                return (False, has_payload or stmt_has_payload, False)
            has_payload = has_payload or stmt_has_payload
            if stmt_terminates:
                return (True, has_payload, True)
        return (True, has_payload, False)

    def stmt_payload_field_uses_are_type_guarded(
        self,
        stmt: HirStatement,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        """执行 exception payload guard 分析“stmt_payload_field_uses_are_type_guarded”。"""
        if self.aliases.stmt_is_record_view_alias_binding(stmt, record_names):
            return (True, False, False)
        if self.aliases.stmt_is_record_view_container_alias_binding(
            stmt, record_names, container_names
        ):
            return (True, False, False)
        if (
            isinstance(stmt, HirVarDecl)
            and (not stmt.is_global)
            and (not stmt.is_nonlocal)
            and (stmt.initializer is not None)
            and self.queries.expr_is_exception_record_container_aggregate_literal(
                stmt.initializer, record_names
            )
        ):
            container_names.add(stmt.name)
            return (True, False, False)
        for container_name in tuple(container_names):
            if self.flow.stmt_redefines_name(stmt, container_name):
                return (False, False, False)
        if isinstance(stmt, HirIf):
            return self.if_payload_field_uses_are_type_guarded(
                stmt, name, aliases, record_names, container_names, guarded_classes
            )
        if isinstance(stmt, HirMatch):
            return self.match_payload_field_uses_are_type_guarded(
                stmt, name, aliases, record_names, container_names, guarded_classes
            )
        if self.flow.stmt_is_exception_record_view_reraise(
            stmt, record_names, container_names
        ):
            return (True, False, True)
        has_payload = False
        for expr in self.host._stmt_expressions(stmt):
            use_kind = self.flow.expr_except_binding_use_kind(name, expr, aliases)
            container_call_use_kind = (
                self.flow.expr_exception_record_container_view_call_use_kind(
                    container_names, expr
                )
            )
            if use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return (False, True, False)
            if container_call_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return (False, True, False)
            if self.queries.expr_is_record_payload_none_check(
                record_names, expr, container_names=container_names
            ):
                continue
            has_payload_field = (
                use_kind is ExceptBindingUseKind.PAYLOAD_FIELD
                or container_call_use_kind is ExceptBindingUseKind.PAYLOAD_FIELD
                or self.host._expr_contains_record_payload_field(
                    expr, record_names, container_names=container_names
                )
            )
            if has_payload_field:
                if not guarded_classes:
                    return (False, True, False)
                if not self.expr_payload_field_uses_match_type_guard(
                    expr, record_names, guarded_classes, container_names=container_names
                ):
                    return (False, True, False)
                has_payload = True
        terminates = isinstance(stmt, (HirReturn, HirRaise, HirBreak, HirContinue))
        return (True, has_payload, terminates)

    def if_payload_field_uses_are_type_guarded(
        self,
        stmt: HirIf,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        """执行 exception payload guard 分析“if_payload_field_uses_are_type_guarded”。"""
        branch_results: list[tuple[bool, bool, bool]] = []
        then_guards = guarded_classes | self.expr_exception_record_type_guard_classes(
            stmt.cond, record_names, container_names=container_names
        )
        if (
            self.flow.expr_except_binding_use_kind(name, stmt.cond, aliases)
            is ExceptBindingUseKind.DYNAMIC_PAYLOAD
        ):
            return (False, False, False)
        branch_results.append(
            self.statements_payload_field_uses_are_type_guarded(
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
                | self.expr_exception_record_type_guard_classes(
                    cond, record_names, container_names=container_names
                )
            )
            if (
                self.flow.expr_except_binding_use_kind(name, cond, aliases)
                is ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return (False, False, False)
            branch_results.append(
                self.statements_payload_field_uses_are_type_guarded(
                    body, name, aliases, record_names, set(container_names), elif_guards
                )
            )
        branch_results.append(
            self.statements_payload_field_uses_are_type_guarded(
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

    def match_payload_field_uses_are_type_guarded(
        self,
        stmt: HirMatch,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        """执行 exception payload guard 分析“match_payload_field_uses_are_type_guarded”。"""
        if (
            self.flow.expr_except_binding_use_kind(name, stmt.subject, aliases)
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
                and self.flow.expr_except_binding_use_kind(
                    name, case.pattern_expr, aliases
                )
                is ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return (False, False, False)
            case_guards = set(guarded_classes)
            if case.guard is not None:
                has_guard = True
                if (
                    self.flow.expr_except_binding_use_kind(name, case.guard, aliases)
                    is ExceptBindingUseKind.DYNAMIC_PAYLOAD
                ):
                    return (False, False, False)
                case_guards |= self.expr_exception_record_type_guard_classes(
                    case.guard, record_names, container_names=container_names
                )
            elif case.kind == "wildcard":
                has_unguarded_wildcard = True
            branch_results.append(
                self.statements_payload_field_uses_are_type_guarded(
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
            or self.host._zero_cost_match_has_exhaustive_bool_literal_cases(stmt)
        ) and all(result[2] for result in branch_results)
        return (True, has_payload, all_terminate)

    def expr_exception_record_type_guard_classes(
        self,
        expr: HirExpression | None,
        record_names: set[str],
        *,
        container_names: set[str] | None = None,
    ) -> set[str]:
        """执行 exception payload guard 分析“expr_exception_record_type_guard_classes”。"""
        if not isinstance(expr, HirExpression):
            return set()
        if isinstance(
            expr, HirIsinstance
        ) and self.flow.expr_is_exception_record_view_expr(
            expr.expr, record_names, container_names
        ):
            class_name = self.queries.hir_type_user_exception_class_name(expr.type)
            return {class_name} if class_name is not None else set()
        if isinstance(expr, HirBinOp) and expr.op == "==":
            class_name = self.type_expr_equality_record_guard_class(
                expr.left, expr.right, record_names, container_names
            )
            if class_name is None:
                class_name = self.type_expr_equality_record_guard_class(
                    expr.right, expr.left, record_names, container_names
                )
            return {class_name} if class_name is not None else set()
        if isinstance(expr, HirBinOp) and expr.op == "and":
            return self.expr_exception_record_type_guard_classes(
                expr.left, record_names, container_names=container_names
            ) | self.expr_exception_record_type_guard_classes(
                expr.right, record_names, container_names=container_names
            )
        return set()

    def type_expr_equality_record_guard_class(
        self,
        lhs: HirExpression | None,
        rhs: HirExpression | None,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> str | None:
        """执行 exception payload guard 分析“type_expr_equality_record_guard_class”。"""
        if not (
            isinstance(lhs, HirTypeExpr)
            and self.flow.expr_is_exception_record_view_expr(
                lhs.expr, record_names, container_names
            )
            and isinstance(rhs, HirTypeExpr)
            and isinstance(rhs.expr, HirNameRef)
        ):
            return None
        class_name = rhs.expr.name
        if class_name in self.host._class_fields:
            return class_name
        return None

    def expr_payload_field_uses_match_type_guard(
        self,
        expr: HirExpression | None,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None = None,
        visiting: set[tuple[int, str, tuple[str, ...]]] | None = None,
    ) -> bool:
        """执行 exception payload guard 分析“expr_payload_field_uses_match_type_guard”。"""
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
        """执行 exception payload guard 分析“exception_record_call_payload_uses_match_type_guard”。"""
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
        """执行 exception payload guard 递归子步骤。"""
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
                return False
            param_index = index + receiver_offset
            if param_index >= len(params):
                return False
            if not self.exception_record_param_payload_uses_match_type_guard(
                resolved, params[param_index], guarded_classes, visiting=visiting
            ):
                return False
            saw_record_arg = True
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
                return False
            param = next((param for param in params if param.name == name), None)
            if param is None:
                return False
            if not self.exception_record_param_payload_uses_match_type_guard(
                resolved, param, guarded_classes, visiting=visiting
            ):
                return False
            saw_record_arg = True
        return saw_record_arg

    def exception_record_param_payload_uses_match_type_guard(
        self,
        func: HirFunction,
        param: HirParam,
        guarded_classes: set[str],
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
        """执行 exception payload guard 分析“exception_record_param_payload_uses_match_type_guard”。"""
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
                self.statements_payload_field_uses_are_type_guarded(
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
