"""异常语句类型推断辅助能力。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, TypeIs, override

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_class_matches
from cyc.features.exceptions import is_exception_record_type
from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirCrefType,
    HirExpression,
    HirNameRef,
    HirPrimitiveType,
    HirRaise,
    HirRefType,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.exception_host import ExceptionInferenceHost

    _ExceptionInferenceHostBase = ExceptionInferenceHost
else:

    class _ExceptionInferenceHostBase:
        pass

__all__: list[str] = ["ExceptionInferenceMixin"]


def _set_exception_constructor_flags(
    self: ExceptionInferenceHost,
    *,
    allow_builtin: bool,
    allow_destructor: bool,
) -> None:
    """通过异常 host contract 更新临时构造器许可状态。"""

    self._allow_builtin_exception_constructor_call = allow_builtin
    self._allow_destructor_exception_constructor_call = allow_destructor


class ExceptionInferenceMixin(_ExceptionInferenceHostBase):
    """校验当前异常 ABI 支持的 raise 表达式形态。"""

    def _infer_raise_stmt(self, stmt: HirRaise) -> None:
        if (
            self._current_function_is_destructor()
            and not self._destructor_allows_direct_raise()
        ):
            raise self._type_error_cls(
                "__del__ cannot raise exceptions in the current exception ABI"
            )
        if stmt.expr is None:
            if not self._except_depth:
                raise self._type_error_cls("bare raise is only valid inside except")
            return
        prev_allow_builtin_exception_ctor = (
            self._allow_builtin_exception_constructor_call
        )
        prev_allow_destructor_exception_ctor = (
            self._allow_destructor_exception_constructor_call
        )
        _set_exception_constructor_flags(
            self,
            allow_builtin=True,
            allow_destructor=self._current_function_is_destructor(),
        )
        try:
            self._infer_expr(stmt.expr)
        finally:
            _set_exception_constructor_flags(
                self,
                allow_builtin=prev_allow_builtin_exception_ctor,
                allow_destructor=prev_allow_destructor_exception_ctor,
            )
        if isinstance(stmt.expr, HirNameRef) and stmt.expr.name in BUILTIN_EXCEPTIONS:
            return
        if self._is_user_exception_name(stmt.expr):
            return
        if self._is_builtin_exception_constructor(stmt.expr):
            self._check_builtin_exception_constructor(stmt.expr)
            return
        if self._is_user_exception_constructor(stmt.expr):
            return
        if self._is_except_exception_binding_raise(stmt.expr):
            return
        if self._is_exception_record_raise(stmt):
            return
        if self._is_user_exception_object_raise(stmt):
            return
        raise self._type_error_cls(
            "raise currently supports built-in exceptions, exception "
            + "classes/constructors, exception object refs/values, ExceptionRecord "
            + "values, or except bindings"
        )

    def _is_builtin_exception_constructor(
        self,
        expr: HirExpression,
    ) -> TypeIs[HirCall]:
        return (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name in BUILTIN_EXCEPTIONS
        )

    def _is_user_exception_constructor(self, expr: HirExpression) -> bool:
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and isinstance(expr.callee.resolved_def, HirClass)
        ):
            return False
        if not self._is_exception_class(expr.callee.resolved_def):
            raise self._type_error_cls(
                f"cannot raise {expr.callee.name}: exception classes must inherit BaseException"
            )
        return expr.resolved_ctor is not None or (not expr.args and not expr.kwargs)

    def _is_user_exception_name(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirNameRef) or not isinstance(
            expr.resolved_def, HirClass
        ):
            return False
        if not self._is_exception_class(expr.resolved_def):
            raise self._type_error_cls(
                f"cannot raise {expr.name}: exception classes must inherit BaseException"
            )
        cls = expr.resolved_def
        fake_call = HirCall(
            callee=HirNameRef(name=expr.name, resolved_def=cls), args=[], kwargs={}
        )
        ctor = self._resolve_constructor(cls, expr.name, fake_call)
        if ctor is not None:
            expr.resolved_exception_constructor = ctor
        return True

    def _is_except_exception_binding_raise(self, expr: HirExpression) -> bool:
        return (
            isinstance(expr, HirNameRef)
            and isinstance(expr.resolved_def, HirVarDecl)
            and expr.resolved_def.is_exception_binding
        )

    def _is_exception_record_raise(self, stmt: HirRaise) -> bool:
        if stmt.expr is None:
            return False
        expr_type = self._resolve_type(stmt.expr.resolved_type)
        if is_exception_record_type(expr_type):
            stmt.raise_metadata.is_exception_record = True
            return True
        return False

    def _is_user_exception_object_raise(self, stmt: HirRaise) -> bool:
        if stmt.expr is None:
            return False
        expr_type = self._resolve_type(stmt.expr.resolved_type)
        mode: Literal["ref", "cref", "value"] | None = None
        class_name: str | None = None
        if isinstance(expr_type, HirRefType):
            inner = self._resolve_type(expr_type.inner)
            if isinstance(inner, HirUnresolvedType) and inner.name in self._classes:
                mode = "ref"
                class_name = inner.name
        elif isinstance(expr_type, HirCrefType):
            inner = self._resolve_type(expr_type.inner)
            if isinstance(inner, HirUnresolvedType) and inner.name in self._classes:
                mode = "cref"
                class_name = inner.name
        elif (
            isinstance(expr_type, HirUnresolvedType) and expr_type.name in self._classes
        ):
            mode = "value"
            class_name = expr_type.name
        if class_name is None:
            return False
        if not self._is_exception_class_name(class_name):
            raise self._type_error_cls(
                f"cannot raise {class_name}: exception classes must inherit BaseException"
            )
        stmt.raise_metadata.object_class_name = class_name
        stmt.raise_metadata.object_mode = mode
        if mode == "ref":
            self._mark_deleted_ref_name(stmt.expr)
        return True

    def _is_exception_class(self, cls: HirClass) -> bool:
        return self._is_exception_class_name(cls.name)

    def _is_exception_class_name(self, cls_name: str) -> bool:
        return exception_class_matches(
            cls_name,
            "BaseException",
            self._classes,
            direct_nominal_base_names,
        )

    def _check_builtin_exception_constructor(self, expr: HirCall) -> None:
        if expr.kwargs:
            raise self._type_error_cls("built-in exception messages must be positional")
        if len(expr.args) > 1:
            raise self._type_error_cls(
                "built-in exception constructor accepts at most one message"
            )
        if expr.args:
            inferred_type = expr.args[0].resolved_type
            if inferred_type is None:
                raise self._type_error_cls(
                    "built-in exception message has no resolved type"
                )
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.STR),
                inferred_type,
            )

    def _current_function_is_destructor(self) -> bool:
        func = self._current_function
        if func is None:
            return False
        return (func.source_name or func.name) == "__del__"

    @override
    def _destructor_allows_direct_raise(self) -> bool:
        return True
