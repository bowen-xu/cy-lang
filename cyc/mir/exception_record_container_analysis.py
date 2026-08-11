"""分析 exception record 容器视图的只读传播。"""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFunction,
    HirIListType,
    HirIsinstance,
    HirListLiteral,
    HirListType,
    HirLiteral,
    HirNameRef,
    HirNode,
    HirParam,
    HirRaise,
    HirSetLiteral,
    HirSetType,
    HirStatement,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeExpr,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVarDecl,
)
from cyc.hir.traversal import direct_hir_children
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_contract import RECORD_ONLY_BINDING_FIELDS, ExceptBindingUseKind

__all__: list[str] = ["ExceptionRecordContainerAnalysisMixin"]


class ExceptionRecordContainerAnalysisMixin:
    """组合 record 容器 literal、参数与只读 view 的安全分析。"""

    def _expr_exception_record_container_view_call_target_use_kind(
        self: ExceptionAnalysisHost,
        container_names: set[str],
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[tuple[int, str]],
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
            if not self._expr_references_names(arg, container_names):
                continue
            if not any(
                self._expr_is_exception_record_container_literal_index_path(
                    arg, container_name
                )
                for container_name in container_names
            ):
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_index = index + receiver_offset
            if param_index >= len(params):
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self._exception_record_param_use_kind(
                resolved, params[param_index], visiting=visiting
            )
            if param_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, param_use_kind)
        for name, arg in (expr.kwargs or {}).items():
            if not self._expr_references_names(arg, container_names):
                continue
            if not any(
                self._expr_is_exception_record_container_literal_index_path(
                    arg, container_name
                )
                for container_name in container_names
            ):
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

    def _exception_record_param_use_kind(
        self: ExceptionAnalysisHost,
        func: HirFunction,
        param: HirParam,
        visiting: set[tuple[int, str]] | None = None,
    ) -> ExceptBindingUseKind:
        if not self._is_exception_record_type(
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
            statements = list(self._walk_statements(func.body))
            for index, stmt in enumerate(statements):
                alias_name, source_name = self._except_binding_alias_pair(stmt)
                if alias_name is not None and source_name in record_names:
                    record_names.add(alias_name)
                    continue
                if isinstance(stmt, HirAssign):
                    target = stmt.target
                    if isinstance(target, HirNameRef) and target.name in record_names:
                        return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if isinstance(stmt, HirVarDecl) and stmt.name in record_names:
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if self._stmt_is_exception_record_view_reraise(stmt, record_names):
                    use_kind = self._merge_except_binding_use_kinds(
                        use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                    )
                    continue
                if isinstance(stmt, HirRaise) and self._expr_references_names(
                    stmt.expr, record_names
                ):
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if self._stmt_is_safe_exception_record_container_view_literal(
                    stmt, record_names, statements[index + 1 :]
                ):
                    use_kind = self._merge_except_binding_use_kinds(
                        use_kind, ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
                    )
                    continue
                for stmt_expr in self._stmt_expressions(stmt):
                    expr_use_kind = self._expr_exception_record_param_use_kind(
                        record_names, stmt_expr, visiting=visiting
                    )
                    if expr_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                        return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                    use_kind = self._merge_except_binding_use_kinds(
                        use_kind, expr_use_kind
                    )
            return use_kind
        finally:
            visiting.remove(key)

    def _stmt_is_safe_exception_record_container_view_literal(
        self: ExceptionAnalysisHost,
        stmt: HirStatement,
        record_names: set[str],
        remaining_statements: list[HirStatement],
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        if not (
            isinstance(stmt, HirVarDecl)
            and (not stmt.is_global)
            and (not stmt.is_nonlocal)
            and (stmt.initializer is not None)
            and self._expr_is_exception_record_container_aggregate_literal(
                stmt.initializer, record_names
            )
        ):
            return False
        local_name = stmt.name
        for later in remaining_statements:
            if self._stmt_redefines_name(later, local_name):
                return False
            if (
                self._except_binding_container_literal_alias_name(later, {local_name})
                is not None
            ):
                continue
            for expr in self._stmt_expressions(later):
                if self._expr_references_names(expr, {local_name}) and (
                    not self._expr_references_exception_record_container_only_as_safe_view(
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

    def _expr_references_exception_record_container_only_as_safe_view(
        self: ExceptionAnalysisHost,
        expr: HirExpression | None,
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
            child
            for child in direct_hir_children(expr)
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
        self: ExceptionAnalysisHost,
        expr: HirExpression | None,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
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
                or self._expr_is_safe_exception_record_container_message_view(
                    arg, local_name
                )
            )
        if isinstance(expr, HirCall):
            return self._expr_is_safe_exception_record_container_view_call(
                expr, local_name, payload_field_allowed=payload_field_allowed
            )
        if (
            payload_field_allowed
            and self._expr_is_exception_record_container_payload_view(expr, local_name)
        ):
            return True
        if (
            direct_container_payload_field_allowed
            and self._expr_is_direct_exception_record_container_payload_field(
                expr, local_name
            )
        ):
            return True
        if (
            payload_field_allowed
            and self._expr_is_exception_record_container_type_guard_view(
                expr, local_name
            )
        ):
            return True
        return self._expr_is_safe_exception_record_container_field_view(
            expr, local_name
        )

    def _expr_is_direct_exception_record_container_payload_field(
        self: ExceptionAnalysisHost, expr: HirExpression | None, local_name: str
    ) -> bool:
        return isinstance(
            expr, HirUnsafeCastExpr
        ) and self._expr_is_exception_record_container_payload_view(
            expr.value, local_name
        )

    def _expr_is_safe_exception_record_container_view_call(
        self: ExceptionAnalysisHost,
        expr: HirCall,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
    ) -> bool:
        if expr.kw_unpack_args or expr.runtime_kwarg_sources:
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        for resolved in targets:
            if not self._exception_record_container_view_call_target_is_safe(
                expr, resolved, local_name, payload_field_allowed=payload_field_allowed
            ):
                return False
        return True

    def _exception_record_container_view_call_target_is_safe(
        self: ExceptionAnalysisHost,
        expr: HirCall,
        resolved: HirFunction,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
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
            if not self._expr_references_names(arg, {local_name}):
                continue
            param_index = index + receiver_offset
            if param_index >= len(params):
                return False
            if isinstance(arg, HirNameRef) and arg.name == local_name:
                if not self._exception_record_container_param_is_safe(
                    resolved,
                    params[param_index],
                    payload_field_allowed=payload_field_allowed,
                ):
                    return False
            else:
                if not self._expr_is_exception_record_container_literal_index_path(
                    arg, local_name
                ):
                    return False
                if not self._exception_record_container_view_param_is_safe(
                    resolved,
                    params[param_index],
                    payload_field_allowed=payload_field_allowed,
                ):
                    return False
            saw_record_arg = True
        for arg_name, arg in (expr.kwargs or {}).items():
            if not self._expr_references_names(arg, {local_name}):
                continue
            param = next((param for param in params if param.name == arg_name), None)
            if param is None:
                return False
            if isinstance(arg, HirNameRef) and arg.name == local_name:
                if not self._exception_record_container_param_is_safe(
                    resolved, param, payload_field_allowed=payload_field_allowed
                ):
                    return False
            else:
                if not self._expr_is_exception_record_container_literal_index_path(
                    arg, local_name
                ):
                    return False
                if not self._exception_record_container_view_param_is_safe(
                    resolved, param, payload_field_allowed=payload_field_allowed
                ):
                    return False
            saw_record_arg = True
        return saw_record_arg

    def _exception_record_container_view_param_is_safe(
        self: ExceptionAnalysisHost,
        func: HirFunction,
        param: HirParam,
        *,
        payload_field_allowed: bool = False,
    ) -> bool:
        use_kind = self._exception_record_param_use_kind(func, param)
        allowed = {
            ExceptBindingUseKind.UNUSED,
            ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }
        if payload_field_allowed:
            allowed.add(ExceptBindingUseKind.PAYLOAD_FIELD)
        return use_kind in allowed

    def _exception_record_container_param_is_safe(
        self: ExceptionAnalysisHost,
        func: HirFunction,
        param: HirParam,
        *,
        payload_field_allowed: bool = False,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        if not self._type_contains_exception_record_view(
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
            for stmt in self._walk_statements(func.body):
                for container_name in tuple(container_names):
                    if self._stmt_redefines_name(stmt, container_name):
                        return False
                alias_name = self._except_binding_container_literal_alias_name(
                    stmt, container_names
                )
                if alias_name is not None:
                    record_names.add(alias_name)
                    continue
                for expr in self._stmt_expressions(stmt):
                    if (
                        self._expr_references_names(expr, container_names)
                        and not self._expr_references_exception_record_container_only_as_safe_view(
                            expr,
                            param.name,
                            payload_field_allowed=payload_field_allowed,
                            direct_container_payload_field_allowed=True,
                        )
                    ):
                        return False
                    if self._expr_references_names(expr, record_names):
                        use_kind = self._expr_exception_record_param_use_kind(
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

    def _expr_is_safe_exception_record_container_message_view(
        self: ExceptionAnalysisHost, expr: HirExpression | None, local_name: str
    ) -> bool:
        return (
            isinstance(expr, HirAttr)
            and expr.name == "message"
            and self._expr_is_exception_record_container_literal_index_path(
                expr.obj, local_name
            )
        )

    def _expr_is_safe_exception_record_container_field_view(
        self: ExceptionAnalysisHost, expr: HirExpression | None, local_name: str
    ) -> bool:
        return (
            isinstance(expr, HirAttr)
            and expr.name in RECORD_ONLY_BINDING_FIELDS
            and self._expr_is_exception_record_container_literal_index_path(
                expr.obj, local_name
            )
        )

    def _expr_is_exception_record_container_payload_view(
        self: ExceptionAnalysisHost, expr: HirExpression | None, local_name: str
    ) -> bool:
        return (
            isinstance(expr, HirAttr)
            and expr.name == "payload"
            and self._expr_is_exception_record_container_literal_index_path(
                expr.obj, local_name
            )
        )

    def _expr_is_exception_record_container_type_guard_view(
        self: ExceptionAnalysisHost, expr: HirExpression | None, local_name: str
    ) -> bool:
        if isinstance(expr, HirIsinstance):
            return self._expr_is_exception_record_container_literal_index_path(
                expr.expr, local_name
            )
        if isinstance(expr, HirTypeExpr):
            return self._expr_is_exception_record_container_literal_index_path(
                expr.expr, local_name
            )
        return False

    def _expr_is_exception_record_container_literal_index_path(
        self: ExceptionAnalysisHost, expr: HirExpression | None, local_name: str
    ) -> bool:
        if not isinstance(expr, HirSubscript) or not isinstance(expr.index, HirLiteral):
            return False
        obj = expr.obj
        if isinstance(obj, HirNameRef):
            return obj.name == local_name
        return self._expr_is_exception_record_container_literal_index_path(
            obj, local_name
        )

    def _expr_is_exception_record_container_literal(
        self: ExceptionAnalysisHost, expr: HirExpression | None, record_names: set[str]
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in record_names
        if isinstance(expr, HirArrayConsExpr):
            return (
                not expr.default_initialized
                and any(
                    self._expr_references_names(element, record_names)
                    for element in expr.elements
                )
                and all(
                    self._expr_is_exception_record_container_literal(
                        element, record_names
                    )
                    for element in expr.elements
                )
            )
        if isinstance(expr, HirListLiteral):
            return any(
                self._expr_references_names(element, record_names)
                for element in expr.elements
            ) and all(
                self._expr_is_exception_record_container_literal(element, record_names)
                for element in expr.elements
            )
        if isinstance(expr, HirTupleLiteral):
            return any(
                self._expr_references_names(element, record_names)
                for element in expr.elements
            ) and all(
                self._expr_is_exception_record_container_literal(element, record_names)
                for element in expr.elements
            )
        if isinstance(expr, HirSetLiteral):
            return any(
                self._expr_references_names(element, record_names)
                for element in expr.elements
            ) and all(
                self._expr_is_exception_record_container_literal(element, record_names)
                for element in expr.elements
            )
        if isinstance(expr, HirDictLiteral):
            return any(
                (
                    self._expr_references_names(value, record_names)
                    for _key, value in expr.entries
                )
            ) and all(
                (
                    isinstance(key, HirLiteral)
                    and (not self._expr_references_names(key, record_names))
                    and self._expr_is_exception_record_container_literal(
                        value, record_names
                    )
                    for key, value in expr.entries
                )
            )
        return isinstance(expr, HirLiteral) and (
            not self._expr_references_names(expr, record_names)
        )

    def _expr_is_exception_record_container_aggregate_literal(
        self: ExceptionAnalysisHost, expr: HirExpression | None, record_names: set[str]
    ) -> bool:
        if isinstance(
            expr,
            (
                HirArrayConsExpr,
                HirListLiteral,
                HirTupleLiteral,
                HirSetLiteral,
                HirDictLiteral,
            ),
        ):
            return self._expr_is_exception_record_container_literal(expr, record_names)
        return False

    def _expr_exception_record_param_use_kind(
        self: ExceptionAnalysisHost,
        record_names: set[str],
        expr: HirNode | None,
        visiting: set[tuple[int, str]] | None = None,
    ) -> ExceptBindingUseKind:
        if expr is None or not isinstance(expr, HirExpression):
            return ExceptBindingUseKind.UNUSED
        if self._expr_is_record_payload_none_check(record_names, expr):
            return ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        if self._expr_is_except_binding_type_id_view(record_names, expr):
            return ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        call_use_kind = self._expr_exception_record_view_call_use_kind(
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
            child_use_kind = self._expr_exception_record_param_use_kind(
                record_names, child, visiting=visiting
            )
            if child_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, child_use_kind)
        return use_kind

    def _is_exception_record_type(
        self: ExceptionAnalysisHost, typ: HirType | None
    ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirUnresolvedType) and typ.name == "ExceptionRecord"

    def _type_contains_exception_record_view(
        self: ExceptionAnalysisHost,
        typ: HirType | None,
        visiting: set[int] | None = None,
    ) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return False
        if self._is_exception_record_type(typ):
            return True
        if visiting is None:
            visiting = set()
        obj_id = id(typ)
        if obj_id in visiting:
            return False
        visiting.add(obj_id)
        try:
            if isinstance(typ, (HirListType, HirIListType, HirSetType, HirArrayType)):
                return self._type_contains_exception_record_view(typ.inner, visiting)
            if isinstance(typ, HirDictType):
                return self._type_contains_exception_record_view(typ.value, visiting)
            if isinstance(typ, HirTupleType):
                return any(
                    self._type_contains_exception_record_view(child, visiting)
                    for child in typ.elements
                )
            return False
        finally:
            visiting.remove(obj_id)

    def _expr_is_record_payload_none_check(
        self: ExceptionAnalysisHost,
        names: set[str],
        expr: HirExpression | None,
        *,
        container_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirBinOp) or expr.op not in {"==", "!="}:
            return False
        return (
            self._expr_is_record_payload_attr(
                names, expr.left, container_names=container_names
            )
            and self._expr_is_none_literal(expr.right)
            or (
                self._expr_is_none_literal(expr.left)
                and self._expr_is_record_payload_attr(
                    names, expr.right, container_names=container_names
                )
            )
        )
