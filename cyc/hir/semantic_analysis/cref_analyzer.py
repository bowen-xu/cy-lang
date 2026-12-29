"""HIR ``cref`` binding and lvalue analysis owned by the semantic session."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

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
from cyc.hir.type_identity import reference_indirection_depth

__all__: list[str] = ["CrefInferenceAnalyzer", "CrefInferenceHost"]


class CrefInferenceHost(Protocol):
    """Declare the minimal semantic capabilities required by the cref analyzer."""

    @property
    def type_error_cls(self) -> type[Exception]:
        """Return the type error exception class."""
        ...

    @property
    def cref_classes(self) -> dict[str, HirClass]:
        """Return the class index of the current module."""
        ...

    @property
    def const_method_self(self) -> bool:
        """Return whether the current method is const."""
        ...

    def resolve_cref_type(self, typ: HirType | None) -> HirType | None:
        """Resolve cref-related types."""
        ...

    def infer_cref_expr(self, expr: HirExpression) -> None:
        """Infer a cref expression."""
        ...

    def is_none_cref_type(self, typ: HirType) -> bool:
        """Check whether a type is a None cref."""
        ...

    def tuple_homogeneous_lvalue_type(
        self, typ: HirTupleType
    ) -> HirType | None:
        """Return the homogeneous element type of a tuple lvalue."""
        ...

    def is_cref_slice_type(self, typ: HirType | None) -> bool:
        """Check whether a type is a cref slice."""
        ...


@dataclass(slots=True)
class CrefInferenceAnalyzer:
    """Own value loading, binding, and writable-target checks for ``cref[T]``."""

    host: CrefInferenceHost

    def value_type(self, typ: HirType | None) -> HirType | None:
        """Return the value type after unwrapping one layer of ``cref``."""

        typ = self.host.resolve_cref_type(typ)
        if isinstance(typ, HirCrefType):
            return self.host.resolve_cref_type(typ.inner)
        return typ

    def coerce_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """Convert a ``cref`` rvalue into a read-only load expression."""

        expr_type = self.host.resolve_cref_type(expr.resolved_type)
        if not isinstance(expr_type, HirCrefType):
            return expr
        resolved_expected = (
            self.host.resolve_cref_type(expected_type)
            if expected_type is not None
            else None
        )
        if isinstance(resolved_expected, HirCrefType) and (
            reference_indirection_depth(expr_type)
            <= reference_indirection_depth(resolved_expected)
        ):
            return expr
        loaded = HirCrefLoadExpr(source=expr)
        loaded.resolved_type = self.host.resolve_cref_type(expr_type.inner)
        loaded.is_readonly = True
        return loaded

    def bind_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        """Bind an expression to a target ``cref`` parameter."""

        expr = self.normalize_lvalue_candidate(expr)
        expr_type = self.host.resolve_cref_type(expr.resolved_type)
        resolved_expected = self.host.resolve_cref_type(expected_type)
        expected_depth = (
            reference_indirection_depth(resolved_expected)
            if resolved_expected is not None
            else reference_indirection_depth(expected_type)
        )
        if isinstance(expr_type, HirCrefType) and (
            reference_indirection_depth(expr_type) >= expected_depth
        ):
            return expr
        if expr_type is not None and self.host.is_none_cref_type(expr_type):
            raise self.host.type_error_cls("Cannot bind None to cref")
        if not self.is_lvalue_expr(expr):
            raise self.host.type_error_cls(
                "cref parameter requires an addressable lvalue"
            )

        bound = HirCrefExpr(target=expr)
        inner_type = self.host.resolve_cref_type(expected_type.inner)
        if inner_type is None:
            raise self.host.type_error_cls(
                "cref parameter has no resolved inner type"
            )
        bound.resolved_type = HirCrefType(inner=inner_type)
        bound.expected_reference_type = bound.resolved_type
        return bound

    def check_writable_target(self, target: HirExpression) -> None:
        """Validate that an assignment target is not a read-only or exception state view."""

        target = self.normalize_lvalue_candidate(target)
        if isinstance(target, HirSubscript) and self.is_slice_subscript(target):
            if self.is_readonly_expr(target.obj):
                raise self.host.type_error_cls("Cannot assign through cref")
            return
        if isinstance(target, HirCall) and not target.args:
            self.host.infer_cref_expr(target.callee)
            callee_type = self.host.resolve_cref_type(target.callee.resolved_type)
            if isinstance(callee_type, HirCrefType):
                raise self.host.type_error_cls("Cannot assign through cref")
            if not isinstance(callee_type, HirRefType):
                raise self.host.type_error_cls(
                    "Assignment target must be an addressable lvalue"
                )
            return
        if not self.is_lvalue_expr(target):
            raise self.host.type_error_cls(
                "Assignment target must be an addressable lvalue"
            )
        if isinstance(target, HirAttr):
            if self.is_except_binding_state_view_attr(
                target
            ) or self.is_exception_record_field_attr(target):
                raise self.host.type_error_cls(
                    "except binding exception state fields are read-only"
                )
            if self.is_readonly_expr(target.obj):
                raise self.host.type_error_cls("Cannot assign through cref")
        if isinstance(target, HirSubscript) and self.is_readonly_expr(target.obj):
            raise self.host.type_error_cls("Cannot assign through cref")

    def is_readonly_expr(self, expr: HirExpression) -> bool:
        """Check whether an expression lies on a read-only reference path."""

        if (
            isinstance(expr, HirNameRef)
            and expr.name == "self"
            and self.host.const_method_self
        ):
            return True
        self.host.infer_cref_expr(expr)
        if expr.is_readonly:
            return True
        if isinstance(self.host.resolve_cref_type(expr.resolved_type), HirCrefType):
            return True
        if isinstance(expr, HirAttr):
            return self.is_readonly_expr(expr.obj)
        if isinstance(expr, HirSubscript):
            return self.is_readonly_expr(expr.obj)
        return False

    def is_lvalue_expr(self, expr: HirExpression) -> bool:
        """Check whether an expression can serve as an address or ``cref`` binding target."""

        expr = self.normalize_lvalue_candidate(expr)
        if isinstance(expr, HirSubscript):
            self.host.infer_cref_expr(expr.obj)
            if self.is_slice_subscript(expr):
                return False
            obj_type = self.host.resolve_cref_type(expr.obj.resolved_type)
            if isinstance(obj_type, HirTupleType):
                if isinstance(expr.index, HirLiteral) and expr.index.kind == "int":
                    return True
                return (
                    self.host.tuple_homogeneous_lvalue_type(obj_type) is not None
                )
            return True
        if isinstance(expr, (HirNameRef, HirAttr, HirSubscript)):
            return True
        if isinstance(expr, HirCall) and not expr.args and not expr.kwargs:
            self.host.infer_cref_expr(expr.callee)
            callee_type = self.host.resolve_cref_type(expr.callee.resolved_type)
            if isinstance(callee_type, HirRefType):
                return True
            return isinstance(self.host.resolve_cref_type(expr.resolved_type), HirRefType)
        return False

    def normalize_lvalue_candidate(self, expr: HirExpression) -> HirExpression:
        """Expand the subscript fallback for a generic class type-object."""

        if isinstance(expr, HirGenericClassTypeObjectExpr):
            fallback = expr.subscript_fallback
            if fallback is not None:
                return fallback
            target = expr.resolved_def
            if not isinstance(target, HirClass):
                self.host.infer_cref_expr(expr)
                return expr.subscript_fallback or expr
        return expr

    def is_slice_subscript(self, expr: HirSubscript) -> bool:
        """Check whether a subscript represents a slice operation."""

        if isinstance(expr.index, HirSlice):
            return True
        self.host.infer_cref_expr(expr.index)
        return self.host.is_cref_slice_type(
            self.host.resolve_cref_type(expr.index.resolved_type)
        )

    def is_except_binding_state_view_attr(self, expr: HirAttr) -> bool:
        """Check whether an attribute is a read-only exception state view bound by except."""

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
        return not self.except_binding_has_object_field(except_decl, expr.name)

    def except_binding_has_object_field(
        self, except_decl: HirVarDecl, field_name: str
    ) -> bool:
        """Check whether the object bound by except declares an exception field."""

        typ = self.host.resolve_cref_type(except_decl.resolved_type)
        if typ is None:
            typ = self.host.resolve_cref_type(except_decl.type_annotation)
        if isinstance(typ, (HirRefType, HirCrefType)):
            typ = self.host.resolve_cref_type(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in self.host.cref_classes:
            field_types = self.host.cref_classes[typ.name].field_types
            return field_name in field_types
        return False

    def is_exception_record_field_attr(self, expr: HirAttr) -> bool:
        """Check whether an attribute is a read-only field of a built-in exception record."""

        if exception_record_field(expr.name) is None:
            return False
        self.host.infer_cref_expr(expr.obj)
        obj_type = self.host.resolve_cref_type(expr.obj.resolved_type)
        return is_exception_record_type(obj_type)
