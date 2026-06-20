"""Exception statement inference helpers."""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirCrefType,
    HirNameRef,
    HirPrimitiveType,
    HirRaise,
    HirRefType,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.mir.exception_abi import is_exception_record_type


class ExceptionInferenceMixin:
    """Validate currently supported built-in exception raise forms."""

    def _infer_raise_stmt(self, stmt: HirRaise) -> None:
        if self._current_function_is_destructor() and not self._destructor_allows_direct_raise():
            raise self._type_error_cls("__del__ cannot raise exceptions in the current exception ABI")
        if stmt.expr is None:
            if not getattr(self, "_except_depth", 0):
                raise self._type_error_cls("bare raise is only valid inside except")
            return
        prev_allow_builtin_exception_ctor = getattr(self, "_allow_builtin_exception_constructor_call", False)
        prev_allow_destructor_exception_ctor = getattr(self, "_allow_destructor_exception_constructor_call", False)
        self._allow_builtin_exception_constructor_call = True
        self._allow_destructor_exception_constructor_call = self._current_function_is_destructor()
        try:
            self._infer_expr(stmt.expr)
        finally:
            self._allow_builtin_exception_constructor_call = prev_allow_builtin_exception_ctor
            self._allow_destructor_exception_constructor_call = prev_allow_destructor_exception_ctor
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
            "raise currently supports built-in exceptions, exception classes/constructors, exception object refs/values, ExceptionRecord values, or except bindings"
        )

    def _is_builtin_exception_constructor(self, expr) -> bool:
        return (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name in BUILTIN_EXCEPTIONS
        )

    def _is_user_exception_constructor(self, expr) -> bool:
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and isinstance(getattr(expr.callee, "resolved_def", None), HirClass)
        ):
            return False
        if not self._is_exception_class(expr.callee.resolved_def):
            raise self._type_error_cls(f"cannot raise {expr.callee.name}: exception classes must inherit BaseException")
        return getattr(expr, "resolved_ctor", None) is not None or (not expr.args and not expr.kwargs)

    def _is_user_exception_name(self, expr) -> bool:
        if not isinstance(expr, HirNameRef) or not isinstance(getattr(expr, "resolved_def", None), HirClass):
            return False
        if not self._is_exception_class(expr.resolved_def):
            raise self._type_error_cls(f"cannot raise {expr.name}: exception classes must inherit BaseException")
        cls = expr.resolved_def
        fake_call = HirCall(callee=HirNameRef(name=expr.name, resolved_def=cls), args=[], kwargs={})
        ctor = self._resolve_constructor(cls, expr.name, fake_call)
        if ctor is not None:
            expr._resolved_exception_ctor = ctor
        return True

    def _is_except_exception_binding_raise(self, expr) -> bool:
        return (
            isinstance(expr, HirNameRef)
            and isinstance(getattr(expr, "resolved_def", None), HirVarDecl)
            and getattr(expr.resolved_def, "_except_exception_binding", False)
        )

    def _is_exception_record_raise(self, stmt: HirRaise) -> bool:
        expr_type = self._resolve_type(getattr(stmt.expr, "resolved_type", None))
        if is_exception_record_type(expr_type):
            stmt._raise_exception_record = True
            return True
        return False

    def _is_user_exception_object_raise(self, stmt: HirRaise) -> bool:
        expr_type = self._resolve_type(getattr(stmt.expr, "resolved_type", None))
        mode = None
        class_name = None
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
        elif isinstance(expr_type, HirUnresolvedType) and expr_type.name in self._classes:
            mode = "value"
            class_name = expr_type.name
        if class_name is None:
            return False
        if not self._is_exception_class_name(class_name):
            raise self._type_error_cls(f"cannot raise {class_name}: exception classes must inherit BaseException")
        stmt._raise_object_class_name = class_name
        stmt._raise_object_mode = mode
        if mode == "value":
            stmt._raise_object_ownership = "move"
        if mode == "ref":
            self._mark_deleted_ref_name(stmt.expr)
        return True

    def _is_exception_class(self, cls: HirClass) -> bool:
        return self._is_exception_class_name(cls.name)

    def _is_exception_class_name(self, cls_name: str) -> bool:
        seen: set[str] = set()
        stack = [cls_name]
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            seen.add(current_name)
            current = self._classes.get(current_name)
            if current is None:
                continue
            for base_name in direct_nominal_base_names(current):
                if base_name in BUILTIN_EXCEPTIONS:
                    return exception_matches(base_name, "BaseException")
                stack.append(base_name)
        return False

    def _check_builtin_exception_constructor(self, expr: HirCall) -> None:
        if expr.kwargs:
            raise self._type_error_cls("built-in exception messages must be positional")
        if len(expr.args) > 1:
            raise self._type_error_cls("built-in exception constructor accepts at most one message")
        if expr.args:
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.STR),
                expr.args[0].resolved_type,
            )

    def _current_function_is_destructor(self) -> bool:
        func = getattr(self, "_current_function", None)
        if func is None:
            return False
        return (getattr(func, "source_name", None) or getattr(func, "name", None)) == "__del__"

    def _destructor_allows_direct_raise(self) -> bool:
        return True
