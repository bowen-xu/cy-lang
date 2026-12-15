"""HIR class-value ``__assign__`` resolution owned by the semantic session."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cyc.hir.call_resolution import lookup_method_overloads, resolve_call_overload
from cyc.hir.class_assignment import clear_resolved_class_assignment
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirClass,
    HirCrefType,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirListLiteral,
    HirNameRef,
    HirRefType,
    HirSetLiteral,
    HirSlice,
    HirSubscript,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
)

__all__: list[str] = [
    "ClassAssignInferenceAnalyzer",
    "ClassAssignInferenceHost",
]


class ClassAssignInferenceHost(Protocol):
    """Declare the minimal semantic capabilities required by the class-value assignment analyzer."""

    @property
    def type_error_cls(self) -> type[Exception]:
        """Return the type error exception class."""
        ...

    @property
    def assign_classes(self) -> dict[str, HirClass]:
        """Return the class index of the current module."""
        ...

    def resolve_assign_type(self, typ: HirType | None) -> HirType | None:
        """Resolve class assignment target type."""
        ...

    def check_assign_target_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability of assignment arguments."""
        ...

    def complete_assign_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None:
        """Complete and coerce assignment call arguments."""
        ...


@dataclass(slots=True)
class ClassAssignInferenceAnalyzer:
    """Owns ``__assign__`` overload resolution for class value initialization and assignment."""

    host: ClassAssignInferenceHost

    def resolve_initializer(self, decl: HirVarDecl) -> None:
        """Resolve and record ``__assign__`` call for class value initialization."""

        clear_resolved_class_assignment(decl)
        if decl.initializer is None:
            return
        if self.is_constructor_initializer(decl.initializer):
            return

        decl_type = self.host.resolve_assign_type(
            decl.resolved_type or decl.type_annotation
        )
        cls = self.class_for_assign_target(decl_type)
        if cls is None:
            return
        if not decl.is_redefinition and self.is_prvalue_call_for_class(
            decl.initializer, cls
        ):
            return
        overloads = lookup_method_overloads(cls, "__assign__", self.host.assign_classes)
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
            check_assignable=self.host.check_assign_target_assignable,
            skip_self=True,
            error_type=self.host.type_error_cls,
        )
        self._complete_assign_args_allowing_rvalue_cref(fake_call, assign_func)
        decl.class_assign_function = assign_func
        decl.class_assign_arguments = fake_call.args

    def resolve_assignment(self, stmt: HirAssign) -> None:
        """Resolve and record ``__assign__`` call for class value assignment."""

        clear_resolved_class_assignment(stmt)
        if (
            isinstance(stmt.target, HirSubscript)
            and stmt.target.resolved_setitem is not None
        ):
            return

        target_type = self.assignment_target_type(stmt.target)
        if target_type is None:
            return

        cls = self.class_for_assign_target(target_type)
        if cls is None or self.is_constructor_for_class(stmt.value, cls):
            return

        overloads = lookup_method_overloads(cls, "__assign__", self.host.assign_classes)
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
            check_assignable=self.host.check_assign_target_assignable,
            skip_self=True,
            error_type=self.host.type_error_cls,
        )
        self._complete_assign_args_allowing_rvalue_cref(fake_call, assign_func)
        stmt.class_assign_function = assign_func
        stmt.class_assign_arguments = fake_call.args

    def assignment_target_type(self, target: HirExpression) -> HirType | None:
        """Return the declared or inferred type of a class assignment target."""

        if isinstance(target, HirNameRef):
            resolved = target.resolved_def
            if isinstance(resolved, HirVarDecl):
                return resolved.resolved_type
        return target.resolved_type

    def resolve_class_value_param_assign(self, func: HirFunction) -> None:
        """Resolve the ``cref`` form of ``__assign__`` for a class value argument."""

        for param in func.params:
            clear_resolved_class_assignment(param)
            cls = self.class_for_assign_target(param.type_annotation)
            if cls is None:
                continue
            overloads = lookup_method_overloads(
                cls, "__assign__", self.host.assign_classes
            )
            if overloads is None:
                continue
            param_type = self.host.resolve_assign_type(param.type_annotation)
            if param_type is None:
                continue
            assign_func = overloads.resolve(
                [HirCrefType(inner=param_type)],
                {},
                resolve_type=self._resolve_type,
                check_assignable=self.host.check_assign_target_assignable,
                skip_self=True,
            )
            if assign_func is not None:
                # Copy source is already provided by the MIR parameter slot; store only trailing defaulted expressions.
                source = HirNameRef(name=param.name)
                source.resolved_type = HirCrefType(inner=param_type)
                call = HirCall(
                    callee=HirNameRef(name="__assign__"), args=[source], kwargs={}
                )
                self.host.complete_assign_call_args(call, assign_func, skip_self=True)
                param.class_assign_function = assign_func
                param.class_assign_arguments = call.args[1:]

    def is_constructor_initializer(self, expr: HirExpression) -> bool:
        """Return whether an expression is a constructor initialization of the same class."""

        call = self._unwrap_constructor_call(expr)
        return (
            call is not None
            and isinstance(call.callee, HirNameRef)
            and isinstance(call.callee.resolved_def, HirClass)
        )

    def is_constructor_for_class(self, expr: HirExpression, cls: HirClass) -> bool:
        """Return whether an expression constructs the specified class."""

        call = self._unwrap_constructor_call(expr)
        return (
            call is not None
            and isinstance(call.callee, HirNameRef)
            and isinstance(call.callee.resolved_def, HirClass)
            and call.callee.resolved_def.name == cls.name
        )

    def is_prvalue_call_for_class(self, expr: HirExpression, cls: HirClass) -> bool:
        """Return whether ``expr`` is a non-dereference call or container literal returning a fresh ``cls`` by value."""

        if isinstance(expr, (HirListLiteral, HirDictLiteral, HirSetLiteral)):
            expr_type = self.host.resolve_assign_type(expr.resolved_type)
            return isinstance(expr_type, HirUnresolvedType) and expr_type.name == cls.name
        call = self._unwrap_constructor_call(expr)
        if call is None:
            return False
        if not call.args and not call.kwargs:
            callee_type = self.host.resolve_assign_type(call.callee.resolved_type)
            if isinstance(callee_type, (HirRefType, HirCrefType)):
                return False
        expr_type = self.host.resolve_assign_type(expr.resolved_type)
        return isinstance(expr_type, HirUnresolvedType) and expr_type.name == cls.name

    def _complete_assign_args_allowing_rvalue_cref(
        self, fake_call: HirCall, assign_func: HirFunction
    ) -> None:
        if not fake_call.args or len(assign_func.params) < 2:
            self.host.complete_assign_call_args(fake_call, assign_func, skip_self=True)
            return
        source_param = assign_func.params[1]
        param_type = self.host.resolve_assign_type(
            source_param.type_annotation or source_param.resolved_type
        )
        source_expr = fake_call.args[0]
        if not isinstance(param_type, HirCrefType) or self._can_bind_cref_directly(
            source_expr
        ):
            self.host.complete_assign_call_args(fake_call, assign_func, skip_self=True)
            return
        placeholder = HirNameRef(name="__assign_rvalue_src__")
        placeholder.resolved_type = param_type
        fake_call.args[0] = placeholder
        self.host.complete_assign_call_args(fake_call, assign_func, skip_self=True)
        fake_call.args[0] = source_expr

    def _can_bind_cref_directly(self, expr: HirExpression) -> bool:
        candidate = expr
        if (
            isinstance(candidate, HirGenericClassTypeObjectExpr)
            and candidate.subscript_fallback is not None
        ):
            candidate = candidate.subscript_fallback
        expr_type = self.host.resolve_assign_type(candidate.resolved_type)
        if isinstance(expr_type, HirCrefType):
            return True
        if isinstance(candidate, HirSubscript):
            if isinstance(candidate.index, HirSlice):
                return False
            if isinstance(candidate.resolved_getitem_function, HirFunction):
                ret = self.host.resolve_assign_type(
                    candidate.resolved_getitem_function.return_type
                )
                return isinstance(ret, (HirRefType, HirCrefType))
            return True
        if isinstance(candidate, (HirNameRef, HirAttr)):
            return True
        if (
            isinstance(candidate, HirCall)
            and not candidate.args
            and not candidate.kwargs
        ):
            callee_type = self.host.resolve_assign_type(candidate.callee.resolved_type)
            return isinstance(callee_type, HirRefType) or isinstance(
                expr_type, HirRefType
            )
        return False

    @staticmethod
    def _unwrap_constructor_call(expr: HirExpression) -> HirCall | None:
        if isinstance(expr, HirGenericClassConsExpr):
            candidate = expr.call_metadata.fallback or expr.resolved_call
            return candidate if isinstance(candidate, HirCall) else None
        return expr if isinstance(expr, HirCall) else None

    def class_for_assign_target(self, typ: HirType | None) -> HirClass | None:
        """Resolve the class capable of performing class assignment from the target type."""

        typ = self.host.resolve_assign_type(typ)
        if isinstance(typ, HirUnresolvedType):
            return self.host.assign_classes.get(typ.name)
        return None

    def _resolve_type(self, typ: HirType) -> HirType:
        resolved = self.host.resolve_assign_type(typ)
        if resolved is None:
            raise self.host.type_error_cls("class assignment type has no resolution")
        return resolved
