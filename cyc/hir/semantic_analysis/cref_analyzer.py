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

__all__: list[str] = ["CrefInferenceAnalyzer", "CrefInferenceHost"]


class CrefInferenceHost(Protocol):
    """声明 cref analyzer 所需的最小语义能力。"""

    @property
    def type_error_cls(self) -> type[Exception]:
        """返回类型错误异常类。"""
        ...

    @property
    def cref_classes(self) -> dict[str, HirClass]:
        """返回当前模块的 class 索引。"""
        ...

    @property
    def const_method_self(self) -> bool:
        """返回当前方法是否为 const。"""
        ...

    def resolve_cref_type(self, typ: HirType | None) -> HirType | None:
        """解析 cref 相关类型。"""
        ...

    def infer_cref_expr(self, expr: HirExpression) -> None:
        """推断 cref 表达式。"""
        ...

    def is_none_cref_type(self, typ: HirType) -> bool:
        """判断类型是否为 None cref。"""
        ...

    def tuple_homogeneous_lvalue_type(
        self, typ: HirTupleType
    ) -> HirType | None:
        """返回 tuple lvalue 的同质元素类型。"""
        ...

    def is_cref_slice_type(self, typ: HirType | None) -> bool:
        """判断类型是否为 cref slice。"""
        ...


@dataclass(slots=True)
class CrefInferenceAnalyzer:
    """拥有 ``cref[T]`` 的值加载、绑定和可写目标判断。"""

    host: CrefInferenceHost

    def value_type(self, typ: HirType | None) -> HirType | None:
        """返回解除一层 ``cref`` 包装后的值类型。"""

        typ = self.host.resolve_cref_type(typ)
        if isinstance(typ, HirCrefType):
            return self.host.resolve_cref_type(typ.inner)
        return typ

    def coerce_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """将 ``cref`` 右值转换为只读加载表达式。"""

        expr_type = self.host.resolve_cref_type(expr.resolved_type)
        if not isinstance(expr_type, HirCrefType):
            return expr
        if expected_type is not None and isinstance(
            self.host.resolve_cref_type(expected_type), HirCrefType
        ):
            return expr
        loaded = HirCrefLoadExpr(source=expr)
        loaded.resolved_type = self.host.resolve_cref_type(expr_type.inner)
        loaded.is_readonly = True
        return loaded

    def bind_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        """将表达式绑定为目标 ``cref`` 参数。"""

        expr = self.normalize_lvalue_candidate(expr)
        expr_type = self.host.resolve_cref_type(expr.resolved_type)
        if isinstance(expr_type, HirCrefType):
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
        """验证赋值目标不是只读或异常状态视图。"""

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
        """判断表达式是否位于只读引用路径上。"""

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
        """判断表达式是否可作为地址或 ``cref`` 绑定目标。"""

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
        if isinstance(expr, HirCall) and not expr.args:
            return isinstance(expr.resolved_type, HirRefType)
        return False

    def normalize_lvalue_candidate(self, expr: HirExpression) -> HirExpression:
        """展开泛型 class type-object 的下标 fallback。"""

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
        """判断下标是否代表切片操作。"""

        if isinstance(expr.index, HirSlice):
            return True
        self.host.infer_cref_expr(expr.index)
        return self.host.is_cref_slice_type(
            self.host.resolve_cref_type(expr.index.resolved_type)
        )

    def is_except_binding_state_view_attr(self, expr: HirAttr) -> bool:
        """判断属性是否为 except 绑定的只读异常状态视图。"""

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
        """判断 except 绑定对应的对象是否声明了异常字段。"""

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
        """判断属性是否为内建异常 record 的只读字段。"""

        if exception_record_field(expr.name) is None:
            return False
        self.host.infer_cref_expr(expr.obj)
        obj_type = self.host.resolve_cref_type(expr.obj.resolved_type)
        return is_exception_record_type(obj_type)
