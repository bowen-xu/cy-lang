"""求解 exception record identity、容器 view 与 use-kind 的递归 flow。"""

from __future__ import annotations

from dataclasses import dataclass

from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirExpression,
    HirExprStmt,
    HirFunction,
    HirGlobal,
    HirIf,
    HirMatch,
    HirNameRef,
    HirNode,
    HirNonlocal,
    HirParam,
    HirPass,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTypeAlias,
    HirVarDecl,
)
from cyc.hir.traversal import direct_hir_children
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_catch_binding_contract import (
    ExceptionRecordIdentityState,
    RecordIdentityVisitKey,
)
from cyc.mir.exception_contract import RECORD_ONLY_BINDING_FIELDS, ExceptBindingUseKind
from cyc.mir.exception_record_base_queries import ExceptionRecordBaseQueries

__all__: list[str] = ["ExceptionRecordFlowAnalyzer"]


@dataclass(slots=True)
class ExceptionRecordFlowAnalyzer:
    """封装必须共享递归状态的 exception record flow 闭包。"""

    host: ExceptionAnalysisHost
    queries: ExceptionRecordBaseQueries

    def stmt_is_exception_record_view_reraise(
        self,
        stmt: HirStatement,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool:
        """执行 exception record flow 分析“stmt_is_exception_record_view_reraise”。"""
        return isinstance(stmt, HirRaise) and self.expr_is_exception_record_view_expr(
            stmt.expr, record_names, container_names
        )

    def expr_is_exception_record_view_expr(
        self,
        expr: HirExpression | None,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool:
        """执行 exception record flow 分析“expr_is_exception_record_view_expr”。"""
        if self.queries.expr_is_exception_record_name(expr, record_names):
            return True
        source_name = self.exception_record_identity_call_source_name(expr)
        if source_name in record_names:
            return True
        return bool(container_names) and any(
            self.queries.expr_is_exception_record_container_literal_index_path(
                expr, container_name
            )
            for container_name in container_names
        )

    def except_binding_alias_pair(
        self, stmt: HirStatement
    ) -> tuple[str | None, str | None]:
        """执行 exception record flow 分析“except_binding_alias_pair”。"""
        if (
            isinstance(stmt, HirVarDecl)
            and (not stmt.is_global)
            and (not stmt.is_nonlocal)
        ):
            if isinstance(stmt.initializer, HirNameRef):
                return (stmt.name, stmt.initializer.name)
            source_name = self.exception_record_identity_call_source_name(
                stmt.initializer
            )
            if source_name is not None:
                return (stmt.name, source_name)
        if isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            if isinstance(stmt.value, HirNameRef):
                return (stmt.target.name, stmt.value.name)
            source_name = self.exception_record_identity_call_source_name(stmt.value)
            if source_name is not None:
                return (stmt.target.name, source_name)
        return (None, None)

    def exception_record_identity_call_source_name(
        self, expr: HirExpression | None, visiting: set[tuple[int, str]] | None = None
    ) -> str | None:
        """执行 exception record flow 分析“exception_record_identity_call_source_name”。"""
        if not isinstance(expr, HirCall):
            return None
        if expr.kw_unpack_args or expr.runtime_kwarg_sources:
            return None
        if len(expr.args) + len(expr.kwargs or {}) != 1:
            return None
        if visiting is None:
            visiting = set()
        targets = self.host._call_target_functions(expr)
        if not targets:
            return None
        source_name: str | None = None
        for resolved in targets:
            candidate = self.exception_record_identity_call_target_source_name(
                expr, resolved, visiting=visiting
            )
            if candidate is None:
                return None
            if source_name is None:
                source_name = candidate
            elif source_name != candidate:
                return None
        return source_name

    def exception_record_identity_call_target_source_name(
        self,
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[RecordIdentityVisitKey],
    ) -> str | None:
        """执行 exception record flow 分析“exception_record_identity_call_target_source_name”。"""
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
        if len(expr.args) == 1 and (not expr.kwargs):
            param_index = receiver_offset
            if param_index >= len(params):
                return None
            param = params[param_index]
            source_name = self.exception_record_identity_arg_source_name(
                expr.args[0], visiting
            )
            if source_name is None:
                return None
        elif not expr.args and len(expr.kwargs or {}) == 1:
            arg_name, arg_expr = next(iter((expr.kwargs or {}).items()))
            param = next((param for param in params if param.name == arg_name), None)
            if param is None:
                return None
            source_name = self.exception_record_identity_arg_source_name(
                arg_expr, visiting
            )
            if source_name is None:
                return None
        else:
            return None
        if not self.function_is_exception_record_identity_return(
            resolved, param.name, visiting=visiting
        ):
            return None
        return source_name

    def exception_record_identity_arg_source_name(
        self, expr: HirExpression | None, visiting: set[RecordIdentityVisitKey]
    ) -> str | None:
        """执行 exception record flow 分析“exception_record_identity_arg_source_name”。"""
        if isinstance(expr, HirNameRef):
            return expr.name
        return self.exception_record_identity_call_source_name(expr, visiting=visiting)

    def function_is_exception_record_identity_return(
        self,
        func: HirFunction,
        param_name: str,
        visiting: set[RecordIdentityVisitKey] | None = None,
    ) -> bool:
        """执行 exception record flow 分析“function_is_exception_record_identity_return”。"""
        if not self.queries.is_exception_record_type(func.return_type):
            return False
        param = next((param for param in func.params if param.name == param_name), None)
        if param is None or not self.queries.is_exception_record_type(
            param.type_annotation or param.resolved_type
        ):
            return False
        state = ExceptionRecordIdentityState(
            record_names={param_name}, visiting=set() if visiting is None else visiting
        )
        key = (id(func), param_name)
        if key in state.visiting:
            return True
        state.visiting.add(key)
        try:
            return self.statements_return_exception_record_identity(
                list(func.body), state.record_names, visiting=state.visiting
            )
        finally:
            state.visiting.remove(key)

    def statements_return_exception_record_identity(
        self,
        body: list[HirStatement],
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        """执行 exception record flow 分析“statements_return_exception_record_identity”。"""
        all_return, _ = self.statements_exception_record_identity_flow(
            body, record_names, visiting=visiting
        )
        return all_return

    def statements_exception_record_identity_flow(
        self,
        body: list[HirStatement],
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> tuple[bool, set[str] | None]:
        """执行 exception record flow 分析“statements_exception_record_identity_flow”。"""
        current_names = set(record_names)
        for stmt in body:
            all_return, fallthrough_names = self.stmt_exception_record_identity_flow(
                stmt, current_names, visiting=visiting
            )
            if all_return and fallthrough_names is None:
                return (True, None)
            if fallthrough_names is None:
                return (False, None)
            current_names = fallthrough_names
        return (False, current_names)

    def stmt_exception_record_identity_flow(
        self,
        stmt: HirStatement,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> tuple[bool, set[str] | None]:
        """执行 exception record flow 分析“stmt_exception_record_identity_flow”。"""
        alias_name, source_name = self.except_binding_alias_pair(stmt)
        if alias_name is not None and source_name in record_names:
            updated_names = set(record_names)
            updated_names.add(alias_name)
            return (False, updated_names)
        if isinstance(stmt, HirReturn):
            if self.return_value_is_exception_record_identity(
                stmt.value, record_names, visiting=visiting
            ):
                return (True, None)
            return (False, None)
        if isinstance(stmt, HirIf):
            return self.if_exception_record_identity_flow(
                stmt, record_names, visiting=visiting
            )
        if isinstance(stmt, HirMatch):
            return self.match_exception_record_identity_flow(
                stmt, record_names, visiting=visiting
            )
        if self.stmt_is_exception_record_identity_view_only(
            stmt, record_names, visiting
        ):
            return (False, set(record_names))
        return (False, None)

    def stmt_is_exception_record_identity_view_only(
        self,
        stmt: HirStatement,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        """执行 exception record flow 分析“stmt_is_exception_record_identity_view_only”。"""
        if isinstance(
            stmt, (HirTypeAlias, HirFunction, HirPass, HirGlobal, HirNonlocal)
        ):
            return True
        if not isinstance(stmt, (HirVarDecl, HirAssign, HirExprStmt)):
            return False
        for name in record_names:
            if self.stmt_redefines_name(stmt, name):
                return False
        for expr in self.host._stmt_expressions(stmt):
            use_kind = self.expr_exception_record_param_use_kind(
                record_names, expr, visiting=visiting
            )
            if use_kind not in {
                ExceptBindingUseKind.UNUSED,
                ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
            }:
                return False
        return True

    def return_value_is_exception_record_identity(
        self,
        value: HirExpression | None,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        """执行 exception record flow 分析“return_value_is_exception_record_identity”。"""
        if isinstance(value, HirNameRef):
            return value.name in record_names
        source_name = self.exception_record_identity_call_source_name(
            value, visiting=visiting
        )
        return source_name in record_names

    def if_exception_record_identity_flow(
        self, stmt: HirIf, record_names: set[str], visiting: set[RecordIdentityVisitKey]
    ) -> tuple[bool, set[str] | None]:
        """执行 exception record flow 分析“if_exception_record_identity_flow”。"""
        if not self.expr_is_exception_record_identity_view_condition(
            stmt.cond, record_names, visiting
        ):
            return (False, None)
        branch_flows = [
            self.statements_exception_record_identity_flow(
                stmt.then_body, record_names, visiting=visiting
            )
        ]
        for cond, body in stmt.elif_clauses:
            if not self.expr_is_exception_record_identity_view_condition(
                cond, record_names, visiting
            ):
                return (False, None)
            branch_flows.append(
                self.statements_exception_record_identity_flow(
                    body, record_names, visiting=visiting
                )
            )
        branch_flows.append(
            self.statements_exception_record_identity_flow(
                stmt.else_body or [], record_names, visiting=visiting
            )
        )
        return self.queries.merge_exception_record_identity_branch_flows(branch_flows)

    def match_exception_record_identity_flow(
        self,
        stmt: HirMatch,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> tuple[bool, set[str] | None]:
        """执行 exception record flow 分析“match_exception_record_identity_flow”。"""
        if not self.expr_is_exception_record_identity_view_condition(
            stmt.subject, record_names, visiting
        ):
            return (False, None)
        if any(case.bind_name is not None for case in stmt.cases):
            return (False, None)
        for case in stmt.cases:
            if case.guard is not None and (
                not self.expr_is_exception_record_identity_view_condition(
                    case.guard, record_names, visiting
                )
            ):
                return (False, None)
        has_guard = any(case.guard is not None for case in stmt.cases)
        has_wildcard = any(case.kind == "wildcard" for case in stmt.cases)
        has_unguarded_wildcard = any(
            case.kind == "wildcard" and case.guard is None for case in stmt.cases
        )
        can_fallthrough_without_case = (
            has_guard
            and (not has_unguarded_wildcard)
            or (
                not has_guard
                and (not has_wildcard)
                and (
                    not self.host._zero_cost_match_has_exhaustive_bool_literal_cases(
                        stmt
                    )
                )
            )
        )
        branch_flows: list[tuple[bool, set[str] | None]] = []
        for case in stmt.cases:
            if case.kind not in {"wildcard", "literal"}:
                return (False, None)
            branch_flows.append(
                self.statements_exception_record_identity_flow(
                    case.body, record_names, visiting=visiting
                )
            )
        if can_fallthrough_without_case:
            branch_flows.append((False, set(record_names)))
        if not branch_flows:
            return (False, None)
        return self.queries.merge_exception_record_identity_branch_flows(branch_flows)

    def expr_is_exception_record_identity_view_condition(
        self,
        expr: HirExpression | None,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        """执行 exception record flow 分析“expr_is_exception_record_identity_view_condition”。"""
        use_kind = self.expr_exception_record_param_use_kind(
            record_names, expr, visiting=visiting
        )
        return use_kind in {
            ExceptBindingUseKind.UNUSED,
            ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }

    def stmt_redefines_name(self, stmt: HirStatement, name: str) -> bool:
        """执行 exception record flow 分析“stmt_redefines_name”。"""
        if isinstance(stmt, HirVarDecl) and stmt.name == name:
            return True
        if isinstance(stmt, HirAssign):
            target = stmt.target
            if isinstance(target, HirNameRef) and target.name == name:
                return True
            if (
                self.expr_except_binding_use_kind(name, target)
                is not ExceptBindingUseKind.UNUSED
            ):
                return True
        return False

    def expr_except_binding_use_kind(
        self,
        name: str,
        expr: HirNode | None,
        record_view_aliases: set[str] | None = None,
    ) -> ExceptBindingUseKind:
        """执行 exception record flow 分析“expr_except_binding_use_kind”。"""
        if not isinstance(expr, HirExpression):
            return ExceptBindingUseKind.UNUSED
        record_view_names = {name}
        if record_view_aliases:
            record_view_names.update(record_view_aliases)
        if self.queries.expr_is_record_payload_none_check(record_view_names, expr):
            return ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        if self.host._expr_is_except_binding_type_id_view(record_view_names, expr):
            return ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        if (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and (expr.obj.name == name)
            and (expr.name == "payload")
        ):
            return ExceptBindingUseKind.PAYLOAD_FIELD
        if (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and record_view_aliases
            and (expr.obj.name in record_view_aliases)
            and (expr.name == "payload")
        ):
            return ExceptBindingUseKind.PAYLOAD_FIELD
        if (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and (expr.obj.name in record_view_names)
            and (expr.name in RECORD_ONLY_BINDING_FIELDS)
        ):
            return ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        call_use_kind = self.expr_exception_record_view_call_use_kind(
            record_view_names, expr
        )
        if call_use_kind is not ExceptBindingUseKind.UNUSED:
            return call_use_kind
        if isinstance(expr, HirNameRef) and expr.name in record_view_names:
            return ExceptBindingUseKind.DYNAMIC_PAYLOAD
        use_kind = ExceptBindingUseKind.UNUSED
        for child in direct_hir_children(expr):
            child_use_kind = self.expr_except_binding_use_kind(
                name, child, record_view_aliases
            )
            if child_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self.queries.merge_except_binding_use_kinds(
                use_kind, child_use_kind
            )
        return use_kind

    def expr_exception_record_view_call_use_kind(
        self,
        record_view_names: set[str],
        expr: HirExpression | None,
        visiting: set[RecordIdentityVisitKey] | None = None,
    ) -> ExceptBindingUseKind:
        """执行 exception record flow 分析“expr_exception_record_view_call_use_kind”。"""
        if not isinstance(expr, HirCall):
            return ExceptBindingUseKind.UNUSED
        if visiting is None:
            visiting = set()
        targets = self.host._call_target_functions(expr)
        if not targets:
            return ExceptBindingUseKind.UNUSED
        use_kind = ExceptBindingUseKind.UNUSED
        for resolved in targets:
            target_use_kind = self.expr_exception_record_view_call_target_use_kind(
                record_view_names, expr, resolved, visiting=visiting
            )
            if target_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self.queries.merge_except_binding_use_kinds(
                use_kind, target_use_kind
            )
        return use_kind

    def expr_exception_record_view_call_target_use_kind(
        self,
        record_view_names: set[str],
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[RecordIdentityVisitKey],
    ) -> ExceptBindingUseKind:
        """执行 exception record flow 分析“expr_exception_record_view_call_target_use_kind”。"""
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
            param_index = index + receiver_offset
            if not self.host._expr_references_names(arg, record_view_names):
                continue
            if not self.expr_is_exception_record_view_expr(arg, record_view_names):
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            if param_index >= len(params):
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self.exception_record_param_use_kind(
                resolved, params[param_index], visiting=visiting
            )
            if param_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self.queries.merge_except_binding_use_kinds(
                use_kind, param_use_kind
            )
        kwargs = expr.kwargs or {}
        for name, arg in kwargs.items():
            if not self.host._expr_references_names(arg, record_view_names):
                continue
            if not self.expr_is_exception_record_view_expr(arg, record_view_names):
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param = next((param for param in params if param.name == name), None)
            if param is None:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self.exception_record_param_use_kind(
                resolved, param, visiting=visiting
            )
            if param_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self.queries.merge_except_binding_use_kinds(
                use_kind, param_use_kind
            )
        return use_kind

    def expr_exception_record_container_view_call_use_kind(
        self,
        container_names: set[str],
        expr: HirExpression | None,
        visiting: set[RecordIdentityVisitKey] | None = None,
    ) -> ExceptBindingUseKind:
        """执行 exception record flow 分析“expr_exception_record_container_view_call_use_kind”。"""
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
        """执行 exception record flow 递归子步骤。"""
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
            if not any(
                self.queries.expr_is_exception_record_container_literal_index_path(
                    arg, container_name
                )
                for container_name in container_names
            ):
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_index = index + receiver_offset
            if param_index >= len(params):
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self.exception_record_param_use_kind(
                resolved, params[param_index], visiting=visiting
            )
            if param_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self.queries.merge_except_binding_use_kinds(
                use_kind, param_use_kind
            )
        for name, arg in (expr.kwargs or {}).items():
            if not self.host._expr_references_names(arg, container_names):
                continue
            if not any(
                self.queries.expr_is_exception_record_container_literal_index_path(
                    arg, container_name
                )
                for container_name in container_names
            ):
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param = next((param for param in params if param.name == name), None)
            if param is None:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self.exception_record_param_use_kind(
                resolved, param, visiting=visiting
            )
            if param_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self.queries.merge_except_binding_use_kinds(
                use_kind, param_use_kind
            )
        return use_kind

    def exception_record_param_use_kind(
        self,
        func: HirFunction,
        param: HirParam,
        visiting: set[tuple[int, str]] | None = None,
    ) -> ExceptBindingUseKind:
        """执行 exception record flow 分析“exception_record_param_use_kind”。"""
        if not self.queries.is_exception_record_type(
            param.type_annotation or param.resolved_type
        ):
            return ExceptBindingUseKind.DYNAMIC_PAYLOAD
        if visiting is None:
            visiting = set()
        key = (id(func), param.name)
        if key in visiting:
            return ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        visiting.add(key)
        record_names = {param.name}
        use_kind = ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        try:
            statements = list(self.host._walk_statements(func.body))
            for index, stmt in enumerate(statements):
                alias_name, source_name = self.except_binding_alias_pair(stmt)
                if alias_name is not None and source_name in record_names:
                    record_names.add(alias_name)
                    continue
                if isinstance(stmt, HirAssign):
                    target = stmt.target
                    if isinstance(target, HirNameRef) and target.name in record_names:
                        return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if isinstance(stmt, HirVarDecl) and stmt.name in record_names:
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if self.stmt_is_exception_record_view_reraise(stmt, record_names):
                    use_kind = self.queries.merge_except_binding_use_kinds(
                        use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                    )
                    continue
                if isinstance(stmt, HirRaise) and self.host._expr_references_names(
                    stmt.expr, record_names
                ):
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if self.stmt_is_safe_exception_record_container_view_literal(
                    stmt, record_names, statements[index + 1 :]
                ):
                    use_kind = self.queries.merge_except_binding_use_kinds(
                        use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                    )
                    continue
                for stmt_expr in self.host._stmt_expressions(stmt):
                    expr_use_kind = self.expr_exception_record_param_use_kind(
                        record_names, stmt_expr, visiting=visiting
                    )
                    if expr_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                        return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                    use_kind = self.queries.merge_except_binding_use_kinds(
                        use_kind, expr_use_kind
                    )
            return use_kind
        finally:
            visiting.remove(key)

    def stmt_is_safe_exception_record_container_view_literal(
        self,
        stmt: HirStatement,
        record_names: set[str],
        remaining_statements: list[HirStatement],
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        """执行 exception record flow 分析“stmt_is_safe_exception_record_container_view_literal”。"""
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
        """执行 exception record flow 递归子步骤。"""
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
        """执行 exception record flow 分析“expr_is_safe_exception_record_container_view”。"""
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
        if (
            payload_field_allowed
            and self.queries.expr_is_exception_record_container_type_guard_view(
                expr, local_name
            )
        ):
            return True
        return self.queries.expr_is_safe_exception_record_container_field_view(
            expr, local_name
        )

    def expr_is_safe_exception_record_container_view_call(
        self, expr: HirCall, local_name: str, *, payload_field_allowed: bool = False
    ) -> bool:
        """执行 exception record flow 分析“expr_is_safe_exception_record_container_view_call”。"""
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
        """执行 exception record flow 分析“exception_record_container_view_call_target_is_safe”。"""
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
        """执行 exception record flow 分析“exception_record_container_view_param_is_safe”。"""
        use_kind = self.exception_record_param_use_kind(func, param)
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
        """执行 exception record flow 分析“exception_record_container_param_is_safe”。"""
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
                        use_kind = self.expr_exception_record_param_use_kind(
                            record_names, expr
                        )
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

    def expr_exception_record_param_use_kind(
        self,
        record_names: set[str],
        expr: HirNode | None,
        visiting: set[tuple[int, str]] | None = None,
    ) -> ExceptBindingUseKind:
        """执行 exception record flow 分析“expr_exception_record_param_use_kind”。"""
        if expr is None or not isinstance(expr, HirExpression):
            return ExceptBindingUseKind.UNUSED
        if self.queries.expr_is_record_payload_none_check(record_names, expr):
            return ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        if self.host._expr_is_except_binding_type_id_view(record_names, expr):
            return ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        call_use_kind = self.expr_exception_record_view_call_use_kind(
            record_names, expr, visiting=visiting
        )
        if call_use_kind is not ExceptBindingUseKind.UNUSED:
            return call_use_kind
        if (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and (expr.obj.name in record_names)
        ):
            if expr.name == "payload":
                return ExceptBindingUseKind.PAYLOAD_FIELD
            if expr.name in RECORD_ONLY_BINDING_FIELDS:
                return ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
            return ExceptBindingUseKind.DYNAMIC_PAYLOAD
        if isinstance(expr, HirNameRef) and expr.name in record_names:
            return ExceptBindingUseKind.DYNAMIC_PAYLOAD
        use_kind = ExceptBindingUseKind.UNUSED
        for child in direct_hir_children(expr):
            child_use_kind = self.expr_exception_record_param_use_kind(
                record_names, child, visiting=visiting
            )
            if child_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self.queries.merge_except_binding_use_kinds(
                use_kind, child_use_kind
            )
        return use_kind
