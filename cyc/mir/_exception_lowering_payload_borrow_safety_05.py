"""Exception lowering 的 payload_borrow_safety 职责分片 5。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirArrayConsExpr,
    HirArrayType,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirFuncType,
    HirFunction,
    HirIListType,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirRefType,
    HirReturn,
    HirSetLiteral,
    HirSetType,
    HirTry,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    _ZERO_COST_DYNAMIC_PAYLOAD_CLEANUP,
    direct_hir_children,
    is_variant_family_type,
)

class _ExceptionLoweringPayloadBorrowSafety05:
    """封装 payload_borrow_safety 相关的 zero-cost EH 行为。"""

    def _expr_is_payload_ref_container_literal(self, expr, payload_ref_names: set[str]) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in payload_ref_names
        if isinstance(expr, HirListLiteral):
            return any(
                self._expr_references_names(element, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(element, payload_ref_names)
                for element in expr.elements
            )
        if isinstance(expr, HirTupleLiteral):
            return any(
                self._expr_references_names(element, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(element, payload_ref_names)
                for element in expr.elements
            )
        if isinstance(expr, HirSetLiteral):
            return any(
                self._expr_references_names(element, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(element, payload_ref_names)
                for element in expr.elements
            )
        if isinstance(expr, HirArrayConsExpr):
            return any(
                self._expr_references_names(element, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(element, payload_ref_names)
                for element in (expr.elements or [])
            )
        if isinstance(expr, HirDictLiteral):
            return any(
                self._expr_references_names(key, payload_ref_names)
                or self._expr_references_names(value, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(key, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(value, payload_ref_names)
                for key, value in expr.entries
            )
        return False

    def _type_contains_ref_to_user_exception_class(
        self,
        typ,
        class_name: str,
        visiting: set[int] | None = None,
    ) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return False
        if visiting is None:
            visiting = set()
        key = id(typ)
        if key in visiting:
            return False
        visiting.add(key)
        if isinstance(typ, (HirRefType, HirCrefType)):
            inner = self._canonical_type(typ.inner)
            if isinstance(inner, HirUnresolvedType) and inner.name == class_name:
                return True
            return self._type_contains_ref_to_user_exception_class(inner, class_name, visiting)
        child_types: list[HirType] = []
        if isinstance(typ, (HirListType, HirIListType, HirSetType, HirArrayType)):
            child_types.append(typ.inner)
        elif isinstance(typ, HirDictType):
            child_types.extend([typ.key, typ.value])
        elif isinstance(typ, HirTupleType):
            child_types.extend(typ.elements)
        elif is_variant_family_type(typ):
            child_types.extend(typ.members)
        elif isinstance(typ, HirFuncType):
            child_types.extend(typ.params)
            if typ.return_type is not None:
                child_types.append(typ.return_type)
        if child_types:
            return any(
                self._type_contains_ref_to_user_exception_class(child, class_name, visiting)
                for child in child_types
            )
        return any(
            self._type_contains_ref_to_user_exception_class(child, class_name, visiting)
            for child in direct_hir_children(typ)
            if isinstance(child, HirType)
        )

    def _function_has_unsupported_user_exception_payload_ref_escape(self, func: HirFunction) -> bool:
        for stmt in self._walk_statements(getattr(func, "body", []) or []):
            if not isinstance(stmt, HirTry):
                continue
            for caught_name, as_name, body in stmt.except_clauses:
                if not as_name or caught_name not in getattr(self, "_class_fields", {}):
                    continue
                aliases = self._except_binding_record_view_alias_info(as_name, body)[0]
                for nested in self._walk_statements(body):
                    if self._stmt_mutates_user_exception_payload_ref(
                        nested,
                        caught_name,
                        as_name,
                        aliases,
                        body,
                    ):
                        return True
                    if self._stmt_stores_user_exception_payload_ref_to_persistent_storage(
                        nested,
                        caught_name,
                        as_name,
                        aliases,
                        body,
                    ):
                        return True
                    if self._stmt_passes_user_exception_payload_ref_to_call(
                        nested,
                        caught_name,
                        as_name,
                        aliases,
                        body,
                    ):
                        return True
                    if (
                        isinstance(nested, HirReturn)
                        and self._return_escapes_user_exception_payload_ref(
                            nested,
                            caught_name,
                            as_name,
                            aliases,
                            body,
                        )
                    ):
                        return True
        return False

    def _zero_cost_catch_payload_class_name(self, caught_name: str | None) -> str | None:
        if caught_name in getattr(self, "_class_fields", {}):
            return caught_name
        return None

    def _zero_cost_catch_cleanup_class_name(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> str | None:
        payload_class_name = self._zero_cost_catch_payload_class_name(caught_name)
        if payload_class_name is not None:
            return payload_class_name
        if self._thrown_names_may_include_user_payload(caught_name, thrown_names):
            return _ZERO_COST_DYNAMIC_PAYLOAD_CLEANUP
        return None
