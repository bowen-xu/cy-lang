"""Exception lowering 的 catch_binding_analysis 职责分片 8。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirArrayConsExpr,
    HirArrayType,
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
    HirSetLiteral,
    HirSetType,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirTypeExpr,
    HirUnresolvedType,
    _ExceptBindingUseKind,
    _ZERO_COST_RECORD_ONLY_BINDING_FIELDS,
    direct_hir_children,
)

class _ExceptionLoweringCatchBindingAnalysis08:
    """封装 catch_binding_analysis 相关的 zero-cost EH 行为。"""

    def _exception_record_container_view_call_target_is_safe(
        self,
        expr: HirCall,
        resolved: HirFunction,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
    ) -> bool:
        params = [
            param for param in getattr(resolved, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        receiver_offset = (
            1
            if params and getattr(params[0], "name", None) == "self" and len(params) == len(expr.args) + 1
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
                if not self._expr_is_exception_record_container_literal_index_path(arg, local_name):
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
                    resolved,
                    param,
                    payload_field_allowed=payload_field_allowed,
                ):
                    return False
            else:
                if not self._expr_is_exception_record_container_literal_index_path(arg, local_name):
                    return False
                if not self._exception_record_container_view_param_is_safe(
                    resolved,
                    param,
                    payload_field_allowed=payload_field_allowed,
                ):
                    return False
            saw_record_arg = True
        return saw_record_arg

    def _exception_record_container_view_param_is_safe(
        self,
        func: HirFunction,
        param,
        *,
        payload_field_allowed: bool = False,
    ) -> bool:
        use_kind = self._exception_record_param_use_kind(func, param)
        allowed = {
            _ExceptBindingUseKind.UNUSED,
            _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }
        if payload_field_allowed:
            allowed.add(_ExceptBindingUseKind.PAYLOAD_FIELD)
        return use_kind in allowed

    def _exception_record_container_param_is_safe(
        self,
        func: HirFunction,
        param,
        *,
        payload_field_allowed: bool = False,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        if not self._type_contains_exception_record_view(getattr(param, "type_annotation", None) or getattr(param, "resolved_type", None)):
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
                alias_name = self._except_binding_container_literal_alias_name(stmt, container_names)
                if alias_name is not None:
                    record_names.add(alias_name)
                    continue
                for expr in self._stmt_expressions(stmt):
                    if self._expr_references_names(expr, container_names):
                        if not self._expr_references_exception_record_container_only_as_safe_view(
                            expr,
                            param.name,
                            payload_field_allowed=payload_field_allowed,
                            direct_container_payload_field_allowed=True,
                        ):
                            return False
                    if self._expr_references_names(expr, record_names):
                        use_kind = self._expr_exception_record_param_use_kind(record_names, expr)
                        allowed = {
                            _ExceptBindingUseKind.UNUSED,
                            _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                        }
                        if payload_field_allowed:
                            allowed.add(_ExceptBindingUseKind.PAYLOAD_FIELD)
                        if use_kind not in allowed:
                            return False
            return True
        finally:
            visiting.remove(key)

    def _expr_is_safe_exception_record_container_message_view(self, expr, local_name: str) -> bool:
        return (
            isinstance(expr, HirAttr)
            and expr.name == "message"
            and self._expr_is_exception_record_container_literal_index_path(expr.obj, local_name)
        )

    def _expr_is_safe_exception_record_container_field_view(self, expr, local_name: str) -> bool:
        return (
            isinstance(expr, HirAttr)
            and expr.name in _ZERO_COST_RECORD_ONLY_BINDING_FIELDS
            and self._expr_is_exception_record_container_literal_index_path(expr.obj, local_name)
        )

    def _expr_is_exception_record_container_payload_view(self, expr, local_name: str) -> bool:
        return (
            isinstance(expr, HirAttr)
            and expr.name == "payload"
            and self._expr_is_exception_record_container_literal_index_path(expr.obj, local_name)
        )

    def _expr_is_exception_record_container_type_guard_view(self, expr, local_name: str) -> bool:
        if isinstance(expr, HirIsinstance):
            return self._expr_is_exception_record_container_literal_index_path(expr.expr, local_name)
        if isinstance(expr, HirTypeExpr):
            return self._expr_is_exception_record_container_literal_index_path(expr.expr, local_name)
        return False

    def _expr_is_exception_record_container_literal_index_path(self, expr, local_name: str) -> bool:
        if not isinstance(expr, HirSubscript) or not isinstance(expr.index, HirLiteral):
            return False
        obj = expr.obj
        if isinstance(obj, HirNameRef):
            return obj.name == local_name
        return self._expr_is_exception_record_container_literal_index_path(obj, local_name)

    def _expr_is_exception_record_container_literal(self, expr, record_names: set[str]) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in record_names
        if isinstance(expr, HirArrayConsExpr):
            return (
                not expr.default_initialized
                and any(self._expr_references_names(element, record_names) for element in expr.elements)
                and all(
                    self._expr_is_exception_record_container_literal(element, record_names)
                    for element in expr.elements
                )
            )
        if isinstance(expr, HirListLiteral):
            return any(self._expr_references_names(element, record_names) for element in expr.elements) and all(
                self._expr_is_exception_record_container_literal(element, record_names)
                for element in expr.elements
            )
        if isinstance(expr, HirTupleLiteral):
            return any(self._expr_references_names(element, record_names) for element in expr.elements) and all(
                self._expr_is_exception_record_container_literal(element, record_names)
                for element in expr.elements
            )
        if isinstance(expr, HirSetLiteral):
            return any(self._expr_references_names(element, record_names) for element in expr.elements) and all(
                self._expr_is_exception_record_container_literal(element, record_names)
                for element in expr.elements
            )
        if isinstance(expr, HirDictLiteral):
            return any(self._expr_references_names(value, record_names) for _key, value in expr.entries) and all(
                isinstance(key, HirLiteral)
                and not self._expr_references_names(key, record_names)
                and self._expr_is_exception_record_container_literal(value, record_names)
                for key, value in expr.entries
            )
        return isinstance(expr, HirLiteral) and not self._expr_references_names(expr, record_names)

    def _expr_is_exception_record_container_aggregate_literal(self, expr, record_names: set[str]) -> bool:
        if isinstance(expr, (HirArrayConsExpr, HirListLiteral, HirTupleLiteral, HirSetLiteral, HirDictLiteral)):
            return self._expr_is_exception_record_container_literal(expr, record_names)
        return False

    def _expr_exception_record_param_use_kind(
        self,
        record_names: set[str],
        expr,
        visiting: set[tuple[int, str]] | None = None,
    ) -> _ExceptBindingUseKind:
        if expr is None or not isinstance(expr, HirExpression):
            return _ExceptBindingUseKind.UNUSED
        if self._expr_is_record_payload_none_check(record_names, expr):
            return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        if self._expr_is_except_binding_type_id_view(record_names, expr):
            return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        call_use_kind = self._expr_exception_record_view_call_use_kind(record_names, expr, visiting=visiting)
        if call_use_kind is not _ExceptBindingUseKind.UNUSED:
            return call_use_kind
        if isinstance(expr, HirAttr) and isinstance(expr.obj, HirNameRef) and expr.obj.name in record_names:
            if expr.name == "payload":
                return _ExceptBindingUseKind.PAYLOAD_FIELD
            if expr.name in _ZERO_COST_RECORD_ONLY_BINDING_FIELDS:
                return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
            return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
        if isinstance(expr, HirNameRef) and expr.name in record_names:
            return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
        use_kind = _ExceptBindingUseKind.UNUSED
        for child in direct_hir_children(expr):
            child_use_kind = self._expr_exception_record_param_use_kind(
                record_names,
                child,
                visiting=visiting,
            )
            if child_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, child_use_kind)
        return use_kind

    def _is_exception_record_type(self, typ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirUnresolvedType) and typ.name == "ExceptionRecord"

    def _type_contains_exception_record_view(self, typ, visiting: set[int] | None = None) -> bool:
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
        self,
        names: set[str],
        expr,
        *,
        container_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirBinOp) or expr.op not in {"==", "!="}:
            return False
        return (
            self._expr_is_record_payload_attr(names, expr.left, container_names=container_names)
            and self._expr_is_none_literal(expr.right)
        ) or (
            self._expr_is_none_literal(expr.left)
            and self._expr_is_record_payload_attr(names, expr.right, container_names=container_names)
        )
