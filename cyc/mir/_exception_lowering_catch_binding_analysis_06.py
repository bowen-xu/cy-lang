"""Exception lowering 的 catch_binding_analysis 职责分片 6。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAssign,
    HirAttr,
    HirCall,
    HirCrefExpr,
    HirExpression,
    HirFunction,
    HirMatch,
    HirNameRef,
    HirRaise,
    HirRefExpr,
    HirVarDecl,
    _ExceptBindingUseKind,
    _ZERO_COST_RECORD_ONLY_BINDING_FIELDS,
    direct_hir_children,
)

class _ExceptionLoweringCatchBindingAnalysis06:
    """封装 catch_binding_analysis 相关的 zero-cost EH 行为。"""

    def _match_exception_record_identity_flow(
        self,
        stmt: HirMatch,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> tuple[bool, set[str] | None]:
        if not self._expr_is_exception_record_identity_view_condition(stmt.subject, record_names, visiting):
            return False, None
        if any(case.bind_name is not None for case in stmt.cases):
            return False, None
        for case in stmt.cases:
            if case.guard is not None and not self._expr_is_exception_record_identity_view_condition(
                case.guard,
                record_names,
                visiting,
            ):
                return False, None
        has_guard = any(case.guard is not None for case in stmt.cases)
        has_wildcard = any(case.kind == "wildcard" for case in stmt.cases)
        has_unguarded_wildcard = any(case.kind == "wildcard" and case.guard is None for case in stmt.cases)
        can_fallthrough_without_case = (
            (has_guard and not has_unguarded_wildcard)
            or (
                not has_guard
                and not has_wildcard
                and not self._zero_cost_match_has_exhaustive_bool_literal_cases(stmt)
            )
        )
        branch_flows: list[tuple[bool, set[str] | None]] = []
        for case in stmt.cases:
            if case.kind not in {"wildcard", "literal"}:
                return False, None
            branch_flows.append(
                self._statements_exception_record_identity_flow(
                    case.body,
                    record_names,
                    visiting=visiting,
                )
            )
        if can_fallthrough_without_case:
            branch_flows.append((False, set(record_names)))
        if not branch_flows:
            return False, None
        return self._merge_exception_record_identity_branch_flows(branch_flows)

    def _match_updates_exception_record_identity_aliases(
        self,
        stmt: HirMatch,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> set[str] | None:
        _, fallthrough_names = self._match_exception_record_identity_flow(
            stmt,
            record_names,
            visiting=visiting,
        )
        return fallthrough_names

    def _merge_exception_record_identity_branch_flows(
        self,
        branch_flows: list[tuple[bool, set[str] | None]],
    ) -> tuple[bool, set[str] | None]:
        fallthrough_sets: list[set[str]] = []
        for all_return, fallthrough_names in branch_flows:
            if not all_return and fallthrough_names is None:
                return False, None
            if fallthrough_names is not None:
                fallthrough_sets.append(set(fallthrough_names))
        if not fallthrough_sets:
            return True, None
        return False, set.intersection(*fallthrough_sets)

    def _expr_is_exception_record_identity_view_condition(
        self,
        expr,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> bool:
        use_kind = self._expr_exception_record_param_use_kind(
            record_names,
            expr,
            visiting=visiting,
        )
        return use_kind in {
            _ExceptBindingUseKind.UNUSED,
            _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }

    def _stmt_redefines_name(self, stmt, name: str) -> bool:
        if isinstance(stmt, HirVarDecl) and stmt.name == name:
            return True
        if isinstance(stmt, HirAssign):
            target = stmt.target
            if isinstance(target, HirNameRef) and target.name == name:
                return True
            if self._expr_except_binding_use_kind(name, target) is not _ExceptBindingUseKind.UNUSED:
                return True
        return False

    def _expr_references_names(self, expr, names: set[str]) -> bool:
        if not names or not isinstance(expr, HirExpression):
            return False
        return any(
            isinstance(node, HirNameRef) and node.name in names
            or isinstance(node, (HirRefExpr, HirCrefExpr))
            and self._expr_references_names(node.target, names)
            for node in self._walk_expressions(expr)
        )

    def _merge_except_binding_use_kinds(
        self,
        lhs: _ExceptBindingUseKind,
        rhs: _ExceptBindingUseKind,
    ) -> _ExceptBindingUseKind:
        precedence = {
            _ExceptBindingUseKind.UNUSED: 0,
            _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW: 1,
            _ExceptBindingUseKind.PAYLOAD_FIELD: 2,
            _ExceptBindingUseKind.DYNAMIC_PAYLOAD: 3,
        }
        return lhs if precedence[lhs] >= precedence[rhs] else rhs

    def _stmt_is_except_binding_current_reraise(
        self,
        stmt,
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
        self,
        name: str,
        expr,
        record_view_aliases: set[str] | None = None,
    ) -> _ExceptBindingUseKind:
        if not isinstance(expr, HirExpression):
            return _ExceptBindingUseKind.UNUSED
        record_view_names = {name}
        if record_view_aliases:
            record_view_names.update(record_view_aliases)
        if self._expr_is_record_payload_none_check(record_view_names, expr):
            return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        if self._expr_is_except_binding_type_id_view(record_view_names, expr):
            return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        if (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and expr.obj.name == name
            and expr.name == "payload"
        ):
            return _ExceptBindingUseKind.PAYLOAD_FIELD
        if (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and record_view_aliases
            and expr.obj.name in record_view_aliases
            and expr.name == "payload"
        ):
            return _ExceptBindingUseKind.PAYLOAD_FIELD
        if (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and expr.obj.name in record_view_names
            and expr.name in _ZERO_COST_RECORD_ONLY_BINDING_FIELDS
        ):
            return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        call_use_kind = self._expr_exception_record_view_call_use_kind(record_view_names, expr)
        if call_use_kind is not _ExceptBindingUseKind.UNUSED:
            return call_use_kind
        if isinstance(expr, HirNameRef) and expr.name in record_view_names:
            return _ExceptBindingUseKind.DYNAMIC_PAYLOAD

        use_kind = _ExceptBindingUseKind.UNUSED
        for child in direct_hir_children(expr):
            child_use_kind = self._expr_except_binding_use_kind(name, child, record_view_aliases)
            if child_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, child_use_kind)
        return use_kind

    def _expr_exception_record_view_call_use_kind(
        self,
        record_view_names: set[str],
        expr,
        visiting: set[tuple[int, str]] | None = None,
    ) -> _ExceptBindingUseKind:
        if not isinstance(expr, HirCall):
            return _ExceptBindingUseKind.UNUSED
        if visiting is None:
            visiting = set()
        targets = self._call_target_functions(expr)
        if not targets:
            return _ExceptBindingUseKind.UNUSED
        use_kind = _ExceptBindingUseKind.UNUSED
        for resolved in targets:
            target_use_kind = self._expr_exception_record_view_call_target_use_kind(
                record_view_names,
                expr,
                resolved,
                visiting=visiting,
            )
            if target_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, target_use_kind)
        return use_kind

    def _expr_exception_record_view_call_target_use_kind(
        self,
        record_view_names: set[str],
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
            param_index = index + receiver_offset
            if not self._expr_references_names(arg, record_view_names):
                continue
            if not self._expr_is_exception_record_view_expr(arg, record_view_names):
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            if param_index >= len(params):
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self._exception_record_param_use_kind(resolved, params[param_index], visiting=visiting)
            if param_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, param_use_kind)
        kwargs = expr.kwargs or {}
        for name, arg in kwargs.items():
            if not self._expr_references_names(arg, record_view_names):
                continue
            if not self._expr_is_exception_record_view_expr(arg, record_view_names):
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param = next((param for param in params if param.name == name), None)
            if param is None:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self._exception_record_param_use_kind(resolved, param, visiting=visiting)
            if param_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, param_use_kind)
        return use_kind

    def _expr_exception_record_container_view_call_use_kind(
        self,
        container_names: set[str],
        expr,
        visiting: set[tuple[int, str]] | None = None,
    ) -> _ExceptBindingUseKind:
        if not container_names or not isinstance(expr, HirCall):
            return _ExceptBindingUseKind.UNUSED
        if visiting is None:
            visiting = set()
        targets = self._call_target_functions(expr)
        if not targets:
            return _ExceptBindingUseKind.UNUSED
        use_kind = _ExceptBindingUseKind.UNUSED
        for resolved in targets:
            target_use_kind = self._expr_exception_record_container_view_call_target_use_kind(
                container_names,
                expr,
                resolved,
                visiting=visiting,
            )
            if target_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, target_use_kind)
        return use_kind
