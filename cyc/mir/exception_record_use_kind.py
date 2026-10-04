"""Exception record view/use-kind 的递归分析闭包。"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirNode,
    HirParam,
    HirRaise,
    HirVarDecl,
)
from cyc.hir.traversal import direct_hir_children
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_catch_binding_contract import RecordIdentityVisitKey
from cyc.mir.exception_contract import RECORD_ONLY_BINDING_FIELDS, ExceptBindingUseKind
from cyc.mir.exception_record_base_queries import ExceptionRecordBaseQueries

if TYPE_CHECKING:
    from cyc.hir.nodes import HirStatement

__all__: list[str] = ["ExceptionRecordUseKindMixin"]


class ExceptionRecordUseKindMixin:
    """封装 exception record 参数、调用和表达式的递归 use-kind 判定。"""

    host: ExceptionAnalysisHost = cast(ExceptionAnalysisHost, object())
    queries: ExceptionRecordBaseQueries = cast(ExceptionRecordBaseQueries, object())

    def expr_except_binding_use_kind(
        self,
        name: str,
        expr: HirNode | None,
        record_view_aliases: set[str] | None = None,
    ) -> ExceptBindingUseKind:
        """分析单个 except binding 表达式的用途。"""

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
            and expr.obj.name == name
            and expr.name == "payload"
        ):
            return ExceptBindingUseKind.PAYLOAD_FIELD
        if (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and record_view_aliases
            and expr.obj.name in record_view_aliases
            and expr.name == "payload"
        ):
            return ExceptBindingUseKind.PAYLOAD_FIELD
        if (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and expr.obj.name in record_view_names
            and expr.name in RECORD_ONLY_BINDING_FIELDS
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
        """分析 exception record view 作为调用参数时的用途。"""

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
        """分析单个调用目标的 exception record 参数用途。"""

        params = [
            param
            for param in resolved.params
            if not param.is_args and not param.is_kwargs
        ]
        receiver_offset = (
            1
            if params
            and params[0].name == "self"
            and len(params) == len(expr.args) + 1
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
        for name, arg in (expr.kwargs or {}).items():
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

    def exception_record_param_use_kind(
        self,
        func: HirFunction,
        param: HirParam,
        visiting: set[tuple[int, str]] | None = None,
    ) -> ExceptBindingUseKind:
        """分析函数参数是否只以 zero-cost exception record view 使用。"""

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

    def expr_exception_record_param_use_kind(
        self,
        record_names: set[str],
        expr: HirNode | None,
        visiting: set[tuple[int, str]] | None = None,
    ) -> ExceptBindingUseKind:
        """分析表达式中 exception record 参数的递归用途。"""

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
            and expr.obj.name in record_names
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

    if TYPE_CHECKING:
        def expr_is_exception_record_view_expr(
            self,
            expr: HirExpression | None,
            record_names: set[str],
            container_names: set[str] | None = None,
        ) -> bool:
            """判断表达式是否保持 exception record view 身份。"""
            _ = (expr, record_names, container_names)
            raise NotImplementedError
        def except_binding_alias_pair(
            self, stmt: HirStatement
        ) -> tuple[str | None, str | None]:
            """提取 except binding 的别名和来源名称。"""
            _ = stmt
            raise NotImplementedError
        def stmt_is_exception_record_view_reraise(
            self,
            stmt: HirStatement,
            record_names: set[str],
            container_names: set[str] | None = None,
        ) -> bool:
            """判断语句是否重新抛出 exception record view。"""
            _ = (stmt, record_names, container_names)
            raise NotImplementedError
        def stmt_is_safe_exception_record_container_view_literal(
            self,
            stmt: HirStatement,
            record_names: set[str],
            remaining_statements: list[HirStatement],
        ) -> bool:
            """判断容器 literal 是否只安全地携带 exception record view。"""
            _ = (stmt, record_names, remaining_statements)
            raise NotImplementedError
