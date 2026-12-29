"""HIR helpers for Cy reference-like types."""

from __future__ import annotations

from collections.abc import Callable
from typing import override

from cyc.features.exceptions import exception_record_field, is_exception_record_type
from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirClass,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirExpression,
    HirGenericClassTypeObjectExpr,
    HirLiteral,
    HirNameRef,
    HirRefType,
    HirSlice,
    HirSubscript,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.hir.semantic_analysis.cref_host import CrefTypeSupportHost
from cyc.hir.type_identity import reference_indirection_depth

__all__: list[str] = ["CrefTypeSupportMixin"]


class CrefTypeSupportMixin(CrefTypeSupportHost):
    """Shared ``cref[T]`` helpers for semantic analysis.

    The mixin expects the host class to provide ``_infer_expr``,
    ``_resolve_type``, and ``_is_none_type``.
    """

    _infer_expr: Callable[[HirExpression], None]
    _resolve_type: Callable[[HirType | None], HirType | None]
    _is_none_type: Callable[[HirType], bool]
    _type_error_cls: type[Exception] = TypeError

    def _value_type(self, typ: HirType | None) -> HirType | None:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirCrefType):
            return self._resolve_type(typ.inner)
        return typ

    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        expr_type = self._resolve_type(expr.resolved_type)
        if not isinstance(expr_type, HirCrefType):
            return expr
        resolved_expected = (
            self._resolve_type(expected_type) if expected_type is not None else None
        )
        if isinstance(resolved_expected, HirCrefType) and (
            reference_indirection_depth(expr_type)
            <= reference_indirection_depth(resolved_expected)
        ):
            return expr
        loaded = HirCrefLoadExpr(source=expr)
        loaded.resolved_type = self._resolve_type(expr_type.inner)
        loaded.is_readonly = True
        return loaded

    def _bind_cref_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        expr = self._normalize_lvalue_candidate(expr)
        expr_type = self._resolve_type(expr.resolved_type)
        resolved_expected = self._resolve_type(expected_type)
        expected_depth = (
            reference_indirection_depth(resolved_expected)
            if resolved_expected is not None
            else reference_indirection_depth(expected_type)
        )
        if isinstance(expr_type, HirCrefType) and (
            reference_indirection_depth(expr_type) >= expected_depth
        ):
            return expr
        if expr_type is not None and self._is_none_type(expr_type):
            raise self._type_error_cls("Cannot bind None to cref")
        if not self._is_lvalue_expr(expr):
            raise self._type_error_cls("cref parameter requires an addressable lvalue")

        bound = HirCrefExpr(target=expr)
        inner_type = self._resolve_type(expected_type.inner)
        if inner_type is None:
            raise self._type_error_cls("cref parameter has no resolved inner type")
        bound.resolved_type = HirCrefType(inner=inner_type)
        bound.expected_reference_type = bound.resolved_type
        return bound

    def _check_writable_target(self, target: HirExpression) -> None:
        target = self._normalize_lvalue_candidate(target)
        if isinstance(target, HirSubscript) and self._is_slice_subscript(target):
            if self._is_readonly_expr(target.obj):
                raise self._type_error_cls("Cannot assign through cref")
            return
        if isinstance(target, HirCall) and not target.args:
            self._infer_expr(target.callee)
            callee_type = self._resolve_type(target.callee.resolved_type)
            if isinstance(callee_type, HirCrefType):
                raise self._type_error_cls("Cannot assign through cref")
            if not isinstance(callee_type, HirRefType):
                raise self._type_error_cls(
                    "Assignment target must be an addressable lvalue"
                )
            return
        if not self._is_lvalue_expr(target):
            raise self._type_error_cls(
                "Assignment target must be an addressable lvalue"
            )
        if isinstance(target, HirAttr):
            if self._is_except_binding_state_view_attr(
                target
            ) or self._is_exception_record_field_attr(target):
                raise self._type_error_cls(
                    "except binding exception state fields are read-only"
                )
            if self._is_readonly_expr(target.obj):
                raise self._type_error_cls("Cannot assign through cref")
        if isinstance(target, HirSubscript) and self._is_readonly_expr(target.obj):
            raise self._type_error_cls("Cannot assign through cref")

    def _is_readonly_expr(self, expr: HirExpression) -> bool:
        if (
            isinstance(expr, HirNameRef)
            and expr.name == "self"
            and self._const_method_self
        ):
            return True
        self._infer_expr(expr)
        if expr.is_readonly:
            return True
        if isinstance(self._resolve_type(expr.resolved_type), HirCrefType):
            return True
        if isinstance(expr, HirAttr):
            return self._is_readonly_expr(expr.obj)
        if isinstance(expr, HirSubscript):
            return self._is_readonly_expr(expr.obj)
        return False

    def _is_lvalue_expr(self, expr: HirExpression) -> bool:
        expr = self._normalize_lvalue_candidate(expr)
        if isinstance(expr, HirSubscript):
            self._infer_expr(expr.obj)
            if self._is_slice_subscript(expr):
                return False
            obj_type = self._resolve_type(expr.obj.resolved_type)
            if isinstance(obj_type, HirTupleType):
                if isinstance(expr.index, HirLiteral) and expr.index.kind == "int":
                    return True
                return self._tuple_homogeneous_lvalue_type(obj_type) is not None
            return True
        if isinstance(expr, (HirNameRef, HirAttr, HirSubscript)):
            return True
        if isinstance(expr, HirCall) and not expr.args and not expr.kwargs:
            self._infer_expr(expr.callee)
            callee_type = self._resolve_type(expr.callee.resolved_type)
            if isinstance(callee_type, HirRefType):
                return True
            return isinstance(self._resolve_type(expr.resolved_type), HirRefType)
        return False

    def _normalize_lvalue_candidate(self, expr: HirExpression) -> HirExpression:
        if isinstance(expr, HirGenericClassTypeObjectExpr):
            fallback = expr.subscript_fallback
            if fallback is not None:
                return fallback
            target = expr.resolved_def
            if not isinstance(target, HirClass):
                self._infer_expr(expr)
                return expr.subscript_fallback or expr
        return expr

    def _is_slice_subscript(self, expr: HirSubscript) -> bool:
        if isinstance(expr.index, HirSlice):
            return True
        self._infer_expr(expr.index)
        return self._is_slice_type(self._resolve_type(expr.index.resolved_type))

    def _is_except_binding_state_view_attr(self, expr: HirAttr) -> bool:
        if exception_record_field(expr.name) is None:
            return False
        if not isinstance(expr.obj, HirNameRef):
            return False
        except_decl = expr.obj.resolved_def
        if (
            not isinstance(except_decl, HirVarDecl)
            or not except_decl.is_exception_binding
        ):
            return False
        return not self._except_binding_has_object_field(except_decl, expr.name)

    @override
    def _except_binding_has_object_field(
        self,
        except_decl: HirVarDecl,
        field_name: str,
    ) -> bool:
        typ = self._resolve_type(except_decl.resolved_type)
        if typ is None:
            typ = self._resolve_type(except_decl.type_annotation)
        if isinstance(typ, (HirRefType, HirCrefType)):
            typ = self._resolve_type(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._classes:
            field_types = self._classes[typ.name].field_types
            return field_name in field_types
        return False

    def _is_exception_record_field_attr(self, expr: HirAttr) -> bool:
        if exception_record_field(expr.name) is None:
            return False
        self._infer_expr(expr.obj)
        obj_type = self._resolve_type(expr.obj.resolved_type)
        return is_exception_record_type(obj_type)
