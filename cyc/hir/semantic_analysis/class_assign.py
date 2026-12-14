"""Class value copy-initialization inference helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from cyc.hir.call_resolution import (
    lookup_method_overloads,
    resolve_call_overload,
)
from cyc.hir.class_assignment import clear_resolved_class_assignment
from cyc.hir.nodes import (
    HirAssign,
    HirCall,
    HirClass,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirGenericClassConsExpr,
    HirNameRef,
    HirSubscript,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
)

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.class_assign_host import ClassAssignInferenceHost

    _ClassAssignInferenceHostBase = ClassAssignInferenceHost
else:

    class _ClassAssignInferenceHostBase:
        pass


__all__: list[str] = ["ClassAssignInferenceMixin"]


class ClassAssignInferenceMixin(_ClassAssignInferenceHostBase):
    """Resolve ``__assign__`` for class value copy initialization."""

    def _resolve_class_assign_initializer(self, decl: HirVarDecl) -> None:
        clear_resolved_class_assignment(decl)
        if decl.initializer is None:
            return
        if self._is_constructor_initializer(decl.initializer):
            return

        decl_type = self._resolve_type(decl.resolved_type or decl.type_annotation)
        cls = self._class_for_assign_target(decl_type)
        if cls is None:
            return

        overloads = lookup_method_overloads(cls, "__assign__", self._classes)
        if overloads is None:
            return

        fake_call = HirCall(
            callee=HirNameRef(name="__assign__"),
            args=[decl.initializer],
            kwargs={},
        )
        fake_call.args[0].resolved_type = decl.initializer.resolved_type
        assign_func = resolve_call_overload(
            overloads,
            f"{cls.name}.__assign__",
            fake_call,
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
            error_type=self._type_error_cls,
        )
        self._complete_and_coerce_call_args(fake_call, assign_func, skip_self=True)
        decl.class_assign_function = assign_func
        decl.class_assign_arguments = fake_call.args

    def _resolve_class_assignment(self, stmt: HirAssign) -> None:
        clear_resolved_class_assignment(stmt)
        if (
            isinstance(stmt.target, HirSubscript)
            and stmt.target.resolved_setitem is not None
        ):
            return

        target_type = self._assignment_target_type(stmt.target)
        if target_type is None:
            return

        cls = self._class_for_assign_target(target_type)
        if cls is None:
            return
        if self._is_constructor_for_class(stmt.value, cls):
            return

        overloads = lookup_method_overloads(cls, "__assign__", self._classes)
        if overloads is None:
            return

        fake_call = HirCall(
            callee=HirNameRef(name="__assign__"), args=[stmt.value], kwargs={}
        )
        fake_call.args[0].resolved_type = stmt.value.resolved_type
        assign_func = resolve_call_overload(
            overloads,
            f"{cls.name}.__assign__",
            fake_call,
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
            error_type=self._type_error_cls,
        )
        self._complete_and_coerce_call_args(fake_call, assign_func, skip_self=True)
        stmt.class_assign_function = assign_func
        stmt.class_assign_arguments = fake_call.args

    def _assignment_target_type(self, target: HirExpression) -> HirType | None:
        if isinstance(target, HirNameRef):
            resolved = target.resolved_def
            if isinstance(resolved, HirVarDecl):
                return resolved.resolved_type
        return target.resolved_type

    @override
    def _resolve_class_value_param_assign(self, func: HirFunction) -> None:
        for param in func.params:
            clear_resolved_class_assignment(param)
            cls = self._class_for_assign_target(param.type_annotation)
            if cls is None:
                continue
            overloads = lookup_method_overloads(cls, "__assign__", self._classes)
            if overloads is None:
                continue
            param_type = self._resolve_type(param.type_annotation)
            if param_type is None:
                continue
            arg_type = HirCrefType(inner=param_type)
            assign_func = overloads.resolve(
                [arg_type],
                {},
                resolve_type=self._resolve_type,
                check_assignable=self._check_assignable,
                skip_self=True,
            )
            if assign_func is None:
                continue
            param.class_assign_function = assign_func

    def _is_constructor_initializer(self, expr: HirExpression) -> bool:
        call = self._unwrap_constructor_call(expr)
        return (
            call is not None
            and isinstance(call.callee, HirNameRef)
            and isinstance(call.callee.resolved_def, HirClass)
        )

    def _is_constructor_for_class(self, expr: HirExpression, cls: HirClass) -> bool:
        call = self._unwrap_constructor_call(expr)
        return (
            call is not None
            and isinstance(call.callee, HirNameRef)
            and isinstance(call.callee.resolved_def, HirClass)
            and call.callee.resolved_def.name == cls.name
        )

    @staticmethod
    def _unwrap_constructor_call(expr: HirExpression) -> HirCall | None:
        if isinstance(expr, HirGenericClassConsExpr):
            candidate = expr.call_metadata.fallback or expr.resolved_call
            return candidate if isinstance(candidate, HirCall) else None
        return expr if isinstance(expr, HirCall) else None

    @override
    def _class_for_assign_target(self, typ: HirType | None) -> HirClass | None:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirUnresolvedType):
            return self._classes.get(typ.name)
        return None
