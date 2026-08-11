"""分析 exception record 在函数与控制流中的身份保持。"""

from __future__ import annotations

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

__all__: list[str] = ["ExceptionRecordIdentityAnalysisMixin"]


class ExceptionRecordIdentityAnalysisMixin:
    """组合 record identity 的调用传播与分支流分析。"""

    def _exception_record_identity_call_target_source_name(
        self: ExceptionAnalysisHost,
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[RecordIdentityVisitKey],
    ) -> str | None:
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
            source_name = self._exception_record_identity_arg_source_name(
                expr.args[0], visiting
            )
            if source_name is None:
                return None
        elif not expr.args and len(expr.kwargs or {}) == 1:
            arg_name, arg_expr = next(iter((expr.kwargs or {}).items()))
            param = next((param for param in params if param.name == arg_name), None)
            if param is None:
                return None
            source_name = self._exception_record_identity_arg_source_name(
                arg_expr, visiting
            )
            if source_name is None:
                return None
        else:
            return None
        if not self._function_is_exception_record_identity_return(
            resolved, param.name, visiting=visiting
        ):
            return None
        return source_name

    def _exception_record_identity_arg_source_name(
        self: ExceptionAnalysisHost,
        expr: HirExpression | None,
        visiting: set[RecordIdentityVisitKey],
    ) -> str | None:
        if isinstance(expr, HirNameRef):
            return expr.name
        return self._exception_record_identity_call_source_name(expr, visiting=visiting)

    def _function_is_exception_record_identity_return(
        self: ExceptionAnalysisHost,
        func: HirFunction,
        param_name: str,
        visiting: set[RecordIdentityVisitKey] | None = None,
    ) -> bool:
        if not self._is_exception_record_type(func.return_type):
            return False
        param = next((param for param in func.params if param.name == param_name), None)
        if param is None or not self._is_exception_record_type(
            param.type_annotation or param.resolved_type
        ):
            return False
        state = ExceptionRecordIdentityState(
            record_names={param_name},
            visiting=set() if visiting is None else visiting,
        )
        key = (id(func), param_name)
        if key in state.visiting:
            return True
        state.visiting.add(key)
        try:
            return self._statements_return_exception_record_identity(
                list(func.body), state.record_names, visiting=state.visiting
            )
        finally:
            state.visiting.remove(key)

    def _statements_return_exception_record_identity(
        self: ExceptionAnalysisHost,
        body: list[HirStatement],
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        all_return, _ = self._statements_exception_record_identity_flow(
            body, record_names, visiting=visiting
        )
        return all_return

    def _statements_exception_record_identity_flow(
        self: ExceptionAnalysisHost,
        body: list[HirStatement],
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> tuple[bool, set[str] | None]:
        current_names = set(record_names)
        for stmt in body:
            all_return, fallthrough_names = self._stmt_exception_record_identity_flow(
                stmt, current_names, visiting=visiting
            )
            if all_return and fallthrough_names is None:
                return (True, None)
            if fallthrough_names is None:
                return (False, None)
            current_names = fallthrough_names
        return (False, current_names)

    def _stmt_exception_record_identity_flow(
        self: ExceptionAnalysisHost,
        stmt: HirStatement,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> tuple[bool, set[str] | None]:
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        if alias_name is not None and source_name in record_names:
            updated_names = set(record_names)
            updated_names.add(alias_name)
            return (False, updated_names)
        if isinstance(stmt, HirReturn):
            if self._return_value_is_exception_record_identity(
                stmt.value, record_names, visiting=visiting
            ):
                return (True, None)
            return (False, None)
        if isinstance(stmt, HirIf):
            return self._if_exception_record_identity_flow(
                stmt, record_names, visiting=visiting
            )
        if isinstance(stmt, HirMatch):
            return self._match_exception_record_identity_flow(
                stmt, record_names, visiting=visiting
            )
        if self._stmt_is_exception_record_identity_view_only(
            stmt, record_names, visiting
        ):
            return (False, set(record_names))
        return (False, None)

    def _statements_update_exception_record_identity_aliases(
        self: ExceptionAnalysisHost,
        body: list[HirStatement],
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> set[str] | None:
        _, fallthrough_names = self._statements_exception_record_identity_flow(
            body, record_names, visiting=visiting
        )
        return fallthrough_names

    def _stmt_is_exception_record_identity_view_only(
        self: ExceptionAnalysisHost,
        stmt: HirStatement,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        if isinstance(
            stmt, (HirTypeAlias, HirFunction, HirPass, HirGlobal, HirNonlocal)
        ):
            return True
        if not isinstance(stmt, (HirVarDecl, HirAssign, HirExprStmt)):
            return False
        for name in record_names:
            if self._stmt_redefines_name(stmt, name):
                return False
        for expr in self._stmt_expressions(stmt):
            use_kind = self._expr_exception_record_param_use_kind(
                record_names, expr, visiting=visiting
            )
            if use_kind not in {
                ExceptBindingUseKind.UNUSED,
                ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
            }:
                return False
        return True

    def _return_value_is_exception_record_identity(
        self: ExceptionAnalysisHost,
        value: HirExpression | None,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        if isinstance(value, HirNameRef):
            return value.name in record_names
        source_name = self._exception_record_identity_call_source_name(
            value, visiting=visiting
        )
        return source_name in record_names

    def _if_returns_exception_record_identity(
        self: ExceptionAnalysisHost,
        stmt: HirIf,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        all_return, fallthrough_names = self._if_exception_record_identity_flow(
            stmt, record_names, visiting=visiting
        )
        return all_return and fallthrough_names is None

    def _if_exception_record_identity_flow(
        self: ExceptionAnalysisHost,
        stmt: HirIf,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> tuple[bool, set[str] | None]:
        if not self._expr_is_exception_record_identity_view_condition(
            stmt.cond, record_names, visiting
        ):
            return (False, None)
        branch_flows = [
            self._statements_exception_record_identity_flow(
                stmt.then_body, record_names, visiting=visiting
            )
        ]
        for cond, body in stmt.elif_clauses:
            if not self._expr_is_exception_record_identity_view_condition(
                cond, record_names, visiting
            ):
                return (False, None)
            branch_flows.append(
                self._statements_exception_record_identity_flow(
                    body, record_names, visiting=visiting
                )
            )
        branch_flows.append(
            self._statements_exception_record_identity_flow(
                stmt.else_body or [], record_names, visiting=visiting
            )
        )
        return self._merge_exception_record_identity_branch_flows(branch_flows)

    def _if_updates_exception_record_identity_aliases(
        self: ExceptionAnalysisHost,
        stmt: HirIf,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> set[str] | None:
        _, fallthrough_names = self._if_exception_record_identity_flow(
            stmt, record_names, visiting=visiting
        )
        return fallthrough_names

    def _match_returns_exception_record_identity(
        self: ExceptionAnalysisHost,
        stmt: HirMatch,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        all_return, fallthrough_names = self._match_exception_record_identity_flow(
            stmt, record_names, visiting=visiting
        )
        return all_return and fallthrough_names is None

    def _match_exception_record_identity_flow(
        self: ExceptionAnalysisHost,
        stmt: HirMatch,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> tuple[bool, set[str] | None]:
        if not self._expr_is_exception_record_identity_view_condition(
            stmt.subject, record_names, visiting
        ):
            return (False, None)
        if any(case.bind_name is not None for case in stmt.cases):
            return (False, None)
        for case in stmt.cases:
            if case.guard is not None and (
                not self._expr_is_exception_record_identity_view_condition(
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
                and (not self._zero_cost_match_has_exhaustive_bool_literal_cases(stmt))
            )
        )
        branch_flows: list[tuple[bool, set[str] | None]] = []
        for case in stmt.cases:
            if case.kind not in {"wildcard", "literal"}:
                return (False, None)
            branch_flows.append(
                self._statements_exception_record_identity_flow(
                    case.body, record_names, visiting=visiting
                )
            )
        if can_fallthrough_without_case:
            branch_flows.append((False, set(record_names)))
        if not branch_flows:
            return (False, None)
        return self._merge_exception_record_identity_branch_flows(branch_flows)

    def _match_updates_exception_record_identity_aliases(
        self: ExceptionAnalysisHost,
        stmt: HirMatch,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> set[str] | None:
        _, fallthrough_names = self._match_exception_record_identity_flow(
            stmt, record_names, visiting=visiting
        )
        return fallthrough_names

    def _merge_exception_record_identity_branch_flows(
        self: ExceptionAnalysisHost, branch_flows: list[tuple[bool, set[str] | None]]
    ) -> tuple[bool, set[str] | None]:
        fallthrough_sets: list[set[str]] = []
        for all_return, fallthrough_names in branch_flows:
            if not all_return and fallthrough_names is None:
                return (False, None)
            if fallthrough_names is not None:
                fallthrough_sets.append(set(fallthrough_names))
        if not fallthrough_sets:
            return (True, None)
        merged_names = set(fallthrough_sets[0])
        for names in fallthrough_sets[1:]:
            merged_names.intersection_update(names)
        return (False, merged_names)

    def _expr_is_exception_record_identity_view_condition(
        self: ExceptionAnalysisHost,
        expr: HirExpression | None,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        use_kind = self._expr_exception_record_param_use_kind(
            record_names, expr, visiting=visiting
        )
        return use_kind in {
            ExceptBindingUseKind.UNUSED,
            ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }

    def _stmt_redefines_name(
        self: ExceptionAnalysisHost, stmt: HirStatement, name: str
    ) -> bool:
        if isinstance(stmt, HirVarDecl) and stmt.name == name:
            return True
        if isinstance(stmt, HirAssign):
            target = stmt.target
            if isinstance(target, HirNameRef) and target.name == name:
                return True
            if (
                self._expr_except_binding_use_kind(name, target)
                is not ExceptBindingUseKind.UNUSED
            ):
                return True
        return False

    def _merge_except_binding_use_kinds(
        self: ExceptionAnalysisHost,
        lhs: ExceptBindingUseKind,
        rhs: ExceptBindingUseKind,
    ) -> ExceptBindingUseKind:
        precedence = {
            ExceptBindingUseKind.UNUSED: 0,
            ExceptBindingUseKind.ZERO_COST_RECORD_VIEW: 1,
            ExceptBindingUseKind.PAYLOAD_FIELD: 2,
            ExceptBindingUseKind.DYNAMIC_PAYLOAD: 3,
        }
        return lhs if precedence[lhs] >= precedence[rhs] else rhs

    def _stmt_is_except_binding_current_reraise(
        self: ExceptionAnalysisHost,
        stmt: HirStatement,
        name: str,
        aliases: set[str] | None = None,
    ) -> bool:
        if not isinstance(stmt, HirRaise):
            return False
        expr = stmt.expr
        names = {name}
        if aliases:
            names.update(aliases)
        return (
            isinstance(expr, HirNameRef)
            and expr.name in names
            and (expr.name != name or self._is_except_binding_reraise(stmt))
        )

    def _expr_except_binding_use_kind(
        self: ExceptionAnalysisHost,
        name: str,
        expr: HirNode | None,
        record_view_aliases: set[str] | None = None,
    ) -> ExceptBindingUseKind:
        if not isinstance(expr, HirExpression):
            return ExceptBindingUseKind.UNUSED
        record_view_names = {name}
        if record_view_aliases:
            record_view_names.update(record_view_aliases)
        if self._expr_is_record_payload_none_check(record_view_names, expr):
            return ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        if self._expr_is_except_binding_type_id_view(record_view_names, expr):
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
        call_use_kind = self._expr_exception_record_view_call_use_kind(
            record_view_names, expr
        )
        if call_use_kind is not ExceptBindingUseKind.UNUSED:
            return call_use_kind
        if isinstance(expr, HirNameRef) and expr.name in record_view_names:
            return ExceptBindingUseKind.DYNAMIC_PAYLOAD
        use_kind = ExceptBindingUseKind.UNUSED
        for child in direct_hir_children(expr):
            child_use_kind = self._expr_except_binding_use_kind(
                name, child, record_view_aliases
            )
            if child_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, child_use_kind)
        return use_kind

    def _expr_exception_record_view_call_use_kind(
        self: ExceptionAnalysisHost,
        record_view_names: set[str],
        expr: HirExpression | None,
        visiting: set[RecordIdentityVisitKey] | None = None,
    ) -> ExceptBindingUseKind:
        if not isinstance(expr, HirCall):
            return ExceptBindingUseKind.UNUSED
        if visiting is None:
            visiting = set()
        targets = self._call_target_functions(expr)
        if not targets:
            return ExceptBindingUseKind.UNUSED
        use_kind = ExceptBindingUseKind.UNUSED
        for resolved in targets:
            target_use_kind = self._expr_exception_record_view_call_target_use_kind(
                record_view_names, expr, resolved, visiting=visiting
            )
            if target_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, target_use_kind)
        return use_kind

    def _expr_exception_record_view_call_target_use_kind(
        self: ExceptionAnalysisHost,
        record_view_names: set[str],
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[RecordIdentityVisitKey],
    ) -> ExceptBindingUseKind:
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
            if not self._expr_references_names(arg, record_view_names):
                continue
            if not self._expr_is_exception_record_view_expr(arg, record_view_names):
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            if param_index >= len(params):
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self._exception_record_param_use_kind(
                resolved, params[param_index], visiting=visiting
            )
            if param_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, param_use_kind)
        kwargs = expr.kwargs or {}
        for name, arg in kwargs.items():
            if not self._expr_references_names(arg, record_view_names):
                continue
            if not self._expr_is_exception_record_view_expr(arg, record_view_names):
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param = next((param for param in params if param.name == name), None)
            if param is None:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self._exception_record_param_use_kind(
                resolved, param, visiting=visiting
            )
            if param_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, param_use_kind)
        return use_kind

    def _expr_exception_record_container_view_call_use_kind(
        self: ExceptionAnalysisHost,
        container_names: set[str],
        expr: HirExpression | None,
        visiting: set[RecordIdentityVisitKey] | None = None,
    ) -> ExceptBindingUseKind:
        if not container_names or not isinstance(expr, HirCall):
            return ExceptBindingUseKind.UNUSED
        if visiting is None:
            visiting = set()
        targets = self._call_target_functions(expr)
        if not targets:
            return ExceptBindingUseKind.UNUSED
        use_kind = ExceptBindingUseKind.UNUSED
        for resolved in targets:
            target_use_kind = (
                self._expr_exception_record_container_view_call_target_use_kind(
                    container_names, expr, resolved, visiting=visiting
                )
            )
            if target_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, target_use_kind)
        return use_kind
