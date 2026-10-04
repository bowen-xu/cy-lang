"""HIR raise 与异常对象检查的 session-owned 职责闭包。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol, TypeIs

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_class_matches
from cyc.features.exceptions import is_exception_record_type
from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirNewExpr,
    HirPrimitiveType,
    HirRaise,
    HirRefType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)

__all__: list[str] = ["ExceptionInferenceAnalyzer", "ExceptionInferenceHost"]


class ExceptionInferenceHost(Protocol):
    """声明 raise analyzer 所需的最小语义能力。"""

    @property
    def type_error_cls(self) -> type[Exception]:
        """返回类型错误异常类。"""
        ...

    @property
    def exception_classes(self) -> dict[str, HirClass]:
        """返回当前模块的异常 class 索引。"""
        ...

    @property
    def current_function(self) -> HirFunction | None:
        """返回当前函数。"""
        ...

    @property
    def except_depth(self) -> int:
        """返回当前 except 嵌套深度。"""
        ...

    @property
    def allow_builtin_exception_constructor_call(self) -> bool:
        """返回是否允许内建异常构造调用。"""
        ...

    @allow_builtin_exception_constructor_call.setter
    def allow_builtin_exception_constructor_call(self, value: bool) -> None:
        """设置是否允许内建异常构造调用。"""
        ...

    @property
    def allow_destructor_exception_constructor_call(self) -> bool:
        """返回是否允许析构函数异常构造调用。"""
        ...

    @allow_destructor_exception_constructor_call.setter
    def allow_destructor_exception_constructor_call(self, value: bool) -> None:
        """设置是否允许析构函数异常构造调用。"""
        ...

    def infer_exception_expr(self, expr: HirExpression) -> None:
        """推断异常表达式。"""
        ...

    def resolve_exception_type(self, typ: HirType | None) -> HirType | None:
        """解析异常相关类型。"""
        ...

    def resolve_exception_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """解析异常构造器。"""
        ...

    def check_exception_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查异常参数的可赋值性。"""
        ...

    def mark_deleted_exception_ref(self, target: HirExpression) -> None:
        """标记已删除的异常引用。"""
        ...

    def destructor_allows_direct_raise(self) -> bool:
        """返回析构函数是否允许直接 raise。"""
        ...


@dataclass(slots=True)
class ExceptionInferenceAnalyzer:
    """拥有 raise 形态校验与异常对象 metadata 写入。"""

    host: ExceptionInferenceHost

    def infer_raise_stmt(self, stmt: HirRaise) -> None:
        """推断 raise 语句并写入异常 ABI metadata。"""

        if (
            self.current_function_is_destructor()
            and not self.host.destructor_allows_direct_raise()
        ):
            raise self.host.type_error_cls(
                "__del__ cannot raise exceptions in the current exception ABI"
            )
        if stmt.expr is None:
            if not self.host.except_depth:
                raise self.host.type_error_cls("bare raise is only valid inside except")
            return
        prev_allow_builtin_exception_ctor = (
            self.host.allow_builtin_exception_constructor_call
        )
        prev_allow_destructor_exception_ctor = (
            self.host.allow_destructor_exception_constructor_call
        )
        self.host.allow_builtin_exception_constructor_call = True
        self.host.allow_destructor_exception_constructor_call = (
            self.current_function_is_destructor()
        )
        try:
            self.host.infer_exception_expr(stmt.expr)
        finally:
            self.host.allow_builtin_exception_constructor_call = (
                prev_allow_builtin_exception_ctor
            )
            self.host.allow_destructor_exception_constructor_call = (
                prev_allow_destructor_exception_ctor
            )
        if isinstance(stmt.expr, HirNameRef) and stmt.expr.name in BUILTIN_EXCEPTIONS:
            return
        if self.is_user_exception_name(stmt.expr):
            return
        if self.is_builtin_exception_constructor(stmt.expr):
            self.check_builtin_exception_constructor(stmt.expr)
            return
        if self.is_user_exception_constructor(stmt.expr):
            return
        if self.is_except_exception_binding_raise(stmt.expr):
            return
        if self.is_exception_record_raise(stmt):
            return
        if self.is_user_exception_object_raise(stmt):
            return
        raise self.host.type_error_cls(
            "raise currently supports built-in exceptions, exception "
            + "classes/constructors, exception object refs/values, ExceptionRecord "
            + "values, or except bindings"
        )

    def is_builtin_exception_constructor(
        self, expr: HirExpression
    ) -> TypeIs[HirCall]:
        """判断表达式是否为内建异常构造调用。"""

        return (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name in BUILTIN_EXCEPTIONS
        )

    def is_user_exception_constructor(self, expr: HirExpression) -> bool:
        """判断表达式是否为用户异常类构造调用。"""

        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and isinstance(expr.callee.resolved_def, HirClass)
        ):
            return False
        if not self.is_exception_class(expr.callee.resolved_def):
            raise self.host.type_error_cls(
                f"cannot raise {expr.callee.name}: exception classes must inherit BaseException"
            )
        return expr.resolved_ctor is not None or (not expr.args and not expr.kwargs)

    def is_user_exception_name(self, expr: HirExpression) -> bool:
        """判断异常类名称并附加其构造器 metadata。"""

        if not isinstance(expr, HirNameRef) or not isinstance(
            expr.resolved_def, HirClass
        ):
            return False
        if not self.is_exception_class(expr.resolved_def):
            raise self.host.type_error_cls(
                f"cannot raise {expr.name}: exception classes must inherit BaseException"
            )
        cls = expr.resolved_def
        fake_call = HirCall(
            callee=HirNameRef(name=expr.name, resolved_def=cls), args=[], kwargs={}
        )
        ctor = self.host.resolve_exception_constructor(cls, expr.name, fake_call)
        if ctor is not None:
            expr.resolved_exception_constructor = ctor
        return True

    def is_except_exception_binding_raise(self, expr: HirExpression) -> bool:
        """判断表达式是否为 except 绑定名称。"""

        return (
            isinstance(expr, HirNameRef)
            and isinstance(expr.resolved_def, HirVarDecl)
            and expr.resolved_def.is_exception_binding
        )

    def is_exception_record_raise(self, stmt: HirRaise) -> bool:
        """判断并标记 ExceptionRecord raise。"""

        if stmt.expr is None:
            return False
        expr_type = self.host.resolve_exception_type(stmt.expr.resolved_type)
        if is_exception_record_type(expr_type):
            stmt.raise_metadata.is_exception_record = True
            return True
        return False

    def is_user_exception_object_raise(self, stmt: HirRaise) -> bool:
        """判断并标记用户异常对象的引用模式和类名。"""

        if stmt.expr is None:
            return False
        expr_type = self.host.resolve_exception_type(stmt.expr.resolved_type)
        mode: Literal["ref", "cref", "value"] | None = None
        class_name: str | None = None
        if isinstance(expr_type, HirRefType):
            inner = self.host.resolve_exception_type(expr_type.inner)
            if isinstance(inner, HirUnresolvedType) and inner.name in self.host.exception_classes:
                mode = "ref"
                class_name = inner.name
        elif isinstance(expr_type, HirCrefType):
            inner = self.host.resolve_exception_type(expr_type.inner)
            if isinstance(inner, HirUnresolvedType) and inner.name in self.host.exception_classes:
                mode = "cref"
                class_name = inner.name
        elif (
            isinstance(expr_type, HirUnresolvedType)
            and expr_type.name in self.host.exception_classes
        ):
            mode = "value"
            class_name = expr_type.name
        if class_name is None:
            return False
        if not self.is_exception_class_name(class_name):
            raise self.host.type_error_cls(
                f"cannot raise {class_name}: exception classes must inherit BaseException"
            )
        stmt.raise_metadata.object_class_name = class_name
        stmt.raise_metadata.object_mode = mode
        if mode == "ref":
            self.host.mark_deleted_exception_ref(stmt.expr)
        return True

    def is_exception_class(self, cls: HirClass) -> bool:
        """判断 class 是否继承 BaseException。"""

        return self.is_exception_class_name(cls.name)

    def is_exception_class_name(self, cls_name: str) -> bool:
        """按当前模块 class 索引判断异常类名。"""

        return exception_class_matches(
            cls_name,
            "BaseException",
            self.host.exception_classes,
            direct_nominal_base_names,
        )

    def check_builtin_exception_constructor(self, expr: HirCall) -> None:
        """验证内建异常构造器的消息参数。"""

        if expr.kwargs:
            raise self.host.type_error_cls("built-in exception messages must be positional")
        if len(expr.args) > 1:
            raise self.host.type_error_cls(
                "built-in exception constructor accepts at most one message"
            )
        if expr.args:
            inferred_type = expr.args[0].resolved_type
            if inferred_type is None:
                raise self.host.type_error_cls(
                    "built-in exception message has no resolved type"
                )
            self.host.check_exception_assignable(
                HirPrimitiveType(kind=PrimitiveKind.STR), inferred_type
            )

    def current_function_is_destructor(self) -> bool:
        """判断当前函数是否为析构函数。"""

        func = self.host.current_function
        if func is None:
            return False
        return (func.source_name or func.name) == "__del__"
