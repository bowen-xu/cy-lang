"""HIR class-value ``__assign__`` resolution owned by the semantic session."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cyc.hir.call_resolution import lookup_method_overloads, resolve_call_overload
from cyc.hir.class_assignment import clear_resolved_class_assignment
from cyc.hir.nodes import (
    HirAssign,
    HirCall,
    HirClass,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirNameRef,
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
        self.host.complete_assign_call_args(fake_call, assign_func, skip_self=True)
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
        self.host.complete_assign_call_args(fake_call, assign_func, skip_self=True)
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

        return (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and isinstance(expr.callee.resolved_def, HirClass)
        )

    def is_constructor_for_class(self, expr: HirExpression, cls: HirClass) -> bool:
        """Return whether an expression constructs the specified class."""

        return (
            self.is_constructor_initializer(expr)
            and isinstance(expr, HirCall)
            and isinstance(expr.callee.resolved_def, HirClass)
            and expr.callee.resolved_def.name == cls.name
        )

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
