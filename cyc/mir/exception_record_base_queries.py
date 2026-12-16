"""Provide stateless record queries shared by catch binding analysis."""

from __future__ import annotations

from dataclasses import dataclass

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCrefType,
    HirDictLiteral,
    HirExpression,
    HirIsinstance,
    HirListLiteral,
    HirLiteral,
    HirNameRef,
    HirRaise,
    HirRefType,
    HirSetLiteral,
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
from cyc.hir.type_identity import std_container_type_args
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_contract import RECORD_ONLY_BINDING_FIELDS, ExceptBindingUseKind

__all__: list[str] = ["ExceptionRecordBaseQueries"]


@dataclass(slots=True)
class ExceptionRecordBaseQueries:
    """Encapsulate record queries that do not depend on recursive flow or payload guards."""

    host: ExceptionAnalysisHost

    def expr_is_exception_record_name(
        self, expr: HirExpression | None, record_names: set[str]
    ) -> bool:
        """Run basic exception record query `expr_is_exception_record_name`."""
        return isinstance(expr, HirNameRef) and expr.name in record_names

    def hir_type_user_exception_class_name(self, typ: HirType | None) -> str | None:
        """Run basic exception record query `hir_type_user_exception_class_name`."""
        if isinstance(typ, (HirRefType, HirCrefType)):
            return self.hir_type_user_exception_class_name(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in self.host._class_fields:
            return typ.name
        return None

    def except_binding_container_literal_alias_name(
        self, stmt: HirStatement, container_names: set[str]
    ) -> str | None:
        """Run basic exception record query `except_binding_container_literal_alias_name`."""
        if not container_names:
            return None
        if (
            isinstance(stmt, HirVarDecl)
            and (not stmt.is_global)
            and (not stmt.is_nonlocal)
            and (stmt.initializer is not None)
            and any(
                self.expr_is_exception_record_container_literal_index_path(
                    stmt.initializer, container_name
                )
                for container_name in container_names
            )
        ):
            return stmt.name
        if (
            isinstance(stmt, HirAssign)
            and isinstance(stmt.target, HirNameRef)
            and any(
                self.expr_is_exception_record_container_literal_index_path(
                    stmt.value, container_name
                )
                for container_name in container_names
            )
        ):
            return stmt.target.name
        return None

    def expr_is_direct_exception_record_alias_payload_field(
        self, expr: HirExpression | None, aliases: set[str]
    ) -> bool:
        """Run basic exception record query `expr_is_direct_exception_record_alias_payload_field`."""
        if isinstance(expr, HirUnsafeCastExpr):
            return self.expr_is_direct_exception_record_alias_payload_field(
                expr.value, aliases
            )
        return (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and (expr.obj.name in aliases)
            and (expr.name == "payload")
        )

    def merge_exception_record_identity_branch_flows(
        self, branch_flows: list[tuple[bool, set[str] | None]]
    ) -> tuple[bool, set[str] | None]:
        """Run basic exception record query `merge_exception_record_identity_branch_flows`."""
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

    def merge_except_binding_use_kinds(
        self, lhs: ExceptBindingUseKind, rhs: ExceptBindingUseKind
    ) -> ExceptBindingUseKind:
        """Run basic exception record query `merge_except_binding_use_kinds`."""
        precedence = {
            ExceptBindingUseKind.UNUSED: 0,
            ExceptBindingUseKind.ZERO_COST_RECORD_VIEW: 1,
            ExceptBindingUseKind.PAYLOAD_FIELD: 2,
            ExceptBindingUseKind.DYNAMIC_PAYLOAD: 3,
        }
        return lhs if precedence[lhs] >= precedence[rhs] else rhs

    def stmt_is_except_binding_current_reraise(
        self, stmt: HirStatement, name: str, aliases: set[str] | None = None
    ) -> bool:
        """Run basic exception record query `stmt_is_except_binding_current_reraise`."""
        if not isinstance(stmt, HirRaise):
            return False
        expr = stmt.expr
        names = {name}
        if aliases:
            names.update(aliases)
        return (
            isinstance(expr, HirNameRef)
            and expr.name in names
            and (expr.name != name or self.host._is_except_binding_reraise(stmt))
        )

    def expr_is_direct_exception_record_container_payload_field(
        self, expr: HirExpression | None, local_name: str
    ) -> bool:
        """Run basic exception record query `expr_is_direct_exception_record_container_payload_field`."""
        return isinstance(
            expr, HirUnsafeCastExpr
        ) and self.expr_is_exception_record_container_payload_view(
            expr.value, local_name
        )

    def expr_is_safe_exception_record_container_message_view(
        self, expr: HirExpression | None, local_name: str
    ) -> bool:
        """Run basic exception record query `expr_is_safe_exception_record_container_message_view`."""
        return (
            isinstance(expr, HirAttr)
            and expr.name == "message"
            and self.expr_is_exception_record_container_literal_index_path(
                expr.obj, local_name
            )
        )

    def expr_is_safe_exception_record_container_field_view(
        self, expr: HirExpression | None, local_name: str
    ) -> bool:
        """Run basic exception record query `expr_is_safe_exception_record_container_field_view`."""
        return (
            isinstance(expr, HirAttr)
            and expr.name in RECORD_ONLY_BINDING_FIELDS
            and self.expr_is_exception_record_container_literal_index_path(
                expr.obj, local_name
            )
        )

    def expr_is_exception_record_container_payload_view(
        self, expr: HirExpression | None, local_name: str
    ) -> bool:
        """Run basic exception record query `expr_is_exception_record_container_payload_view`."""
        return (
            isinstance(expr, HirAttr)
            and expr.name == "payload"
            and self.expr_is_exception_record_container_literal_index_path(
                expr.obj, local_name
            )
        )

    def expr_is_exception_record_container_type_guard_view(
        self, expr: HirExpression | None, local_name: str
    ) -> bool:
        """Run basic exception record query `expr_is_exception_record_container_type_guard_view`."""
        if isinstance(expr, HirIsinstance):
            return self.expr_is_exception_record_container_literal_index_path(
                expr.expr, local_name
            )
        if isinstance(expr, HirTypeExpr):
            return self.expr_is_exception_record_container_literal_index_path(
                expr.expr, local_name
            )
        return False

    def expr_is_exception_record_container_literal_index_path(
        self, expr: HirExpression | None, local_name: str
    ) -> bool:
        """Run basic exception record query `expr_is_exception_record_container_literal_index_path`."""
        if not isinstance(expr, HirSubscript) or not isinstance(expr.index, HirLiteral):
            return False
        obj = expr.obj
        if isinstance(obj, HirNameRef):
            return obj.name == local_name
        return self.expr_is_exception_record_container_literal_index_path(
            obj, local_name
        )

    def expr_is_exception_record_container_literal(
        self, expr: HirExpression | None, record_names: set[str]
    ) -> bool:
        """Run basic exception record query `expr_is_exception_record_container_literal`."""
        if isinstance(expr, HirNameRef):
            return expr.name in record_names
        if isinstance(expr, HirArrayConsExpr):
            return (
                not expr.default_initialized
                and any(
                    self.host._expr_references_names(element, record_names)
                    for element in expr.elements
                )
                and all(
                    self.expr_is_exception_record_container_literal(
                        element, record_names
                    )
                    for element in expr.elements
                )
            )
        if isinstance(expr, HirListLiteral):
            return any(
                self.host._expr_references_names(element, record_names)
                for element in expr.elements
            ) and all(
                self.expr_is_exception_record_container_literal(element, record_names)
                for element in expr.elements
            )
        if isinstance(expr, HirTupleLiteral):
            return any(
                self.host._expr_references_names(element, record_names)
                for element in expr.elements
            ) and all(
                self.expr_is_exception_record_container_literal(element, record_names)
                for element in expr.elements
            )
        if isinstance(expr, HirSetLiteral):
            return any(
                self.host._expr_references_names(element, record_names)
                for element in expr.elements
            ) and all(
                self.expr_is_exception_record_container_literal(element, record_names)
                for element in expr.elements
            )
        if isinstance(expr, HirDictLiteral):
            return any(
                (
                    self.host._expr_references_names(value, record_names)
                    for _key, value in expr.entries
                )
            ) and all(
                (
                    isinstance(key, HirLiteral)
                    and (not self.host._expr_references_names(key, record_names))
                    and self.expr_is_exception_record_container_literal(
                        value, record_names
                    )
                    for key, value in expr.entries
                )
            )
        return isinstance(expr, HirLiteral) and (
            not self.host._expr_references_names(expr, record_names)
        )

    def expr_is_exception_record_container_aggregate_literal(
        self, expr: HirExpression | None, record_names: set[str]
    ) -> bool:
        """Run basic exception record query `expr_is_exception_record_container_aggregate_literal`."""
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
            return self.expr_is_exception_record_container_literal(expr, record_names)
        return False

    def is_exception_record_type(self, typ: HirType | None) -> bool:
        """Run basic exception record query `is_exception_record_type`."""
        typ = self.host._canonical_type(typ)
        return isinstance(typ, HirUnresolvedType) and typ.name == "ExceptionRecord"

    def type_contains_exception_record_view(
        self, typ: HirType | None, visiting: set[int] | None = None
    ) -> bool:
        """Run basic exception record query `type_contains_exception_record_view`."""
        typ = self.host._canonical_type(typ)
        if typ is None:
            return False
        if self.is_exception_record_type(typ):
            return True
        if visiting is None:
            visiting = set()
        obj_id = id(typ)
        if obj_id in visiting:
            return False
        visiting.add(obj_id)
        try:
            if isinstance(typ, HirArrayType):
                return self.type_contains_exception_record_view(typ.inner, visiting)
            list_args = std_container_type_args(typ, self.host._classes, "list")
            if list_args is not None and len(list_args) == 1:
                return self.type_contains_exception_record_view(list_args[0], visiting)
            set_args = std_container_type_args(typ, self.host._classes, "set")
            if set_args is not None and len(set_args) == 1:
                return self.type_contains_exception_record_view(set_args[0], visiting)
            dict_args = std_container_type_args(typ, self.host._classes, "dict")
            if dict_args is not None and len(dict_args) == 2:
                return self.type_contains_exception_record_view(dict_args[1], visiting)
            if isinstance(typ, HirTupleType):
                return any(
                    self.type_contains_exception_record_view(child, visiting)
                    for child in typ.elements
                )
            return False
        finally:
            visiting.remove(obj_id)

    def expr_is_record_payload_none_check(
        self,
        names: set[str],
        expr: HirExpression | None,
        *,
        container_names: set[str] | None = None,
    ) -> bool:
        """Run basic exception record query `expr_is_record_payload_none_check`."""
        if not isinstance(expr, HirBinOp) or expr.op not in {"==", "!="}:
            return False
        return (
            self.host._expr_is_record_payload_attr(
                names, expr.left, container_names=container_names
            )
            and self.host._expr_is_none_literal(expr.right)
            or (
                self.host._expr_is_none_literal(expr.left)
                and self.host._expr_is_record_payload_attr(
                    names, expr.right, container_names=container_names
                )
            )
        )
