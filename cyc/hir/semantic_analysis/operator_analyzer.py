"""HIR operator overload resolution owned by the semantic session."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from cyc.hir.call_resolution import lookup_method_overloads
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import (
    HirBinOp,
    HirClass,
    HirExpression,
    HirFunction,
    HirGenericParam,
    HirParam,
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)

__all__: list[str] = ["OperatorInferenceAnalyzer", "OperatorInferenceHost"]


class OperatorInferenceHost(Protocol):
    """Declares the minimal semantic capabilities required by the operator analyzer."""

    @property
    def type_error_cls(self) -> type[Exception]:
        """Returns the type-error exception class."""
        ...

    @property
    def operator_classes(self) -> dict[str, HirClass]:
        """Returns the operator class index for the current module."""
        ...

    def resolve_operator_type(self, typ: HirType | None) -> HirType | None:
        """Resolves operator-related types."""
        ...

    def infer_operator_expr(self, expr: HirExpression) -> None:
        """Infers operator expressions."""
        ...

    def check_operator_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Checks assignability of operator parameters."""
        ...

    def callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """Returns the callable parameter list."""
        ...

    def coerce_operator_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: Sequence[HirGenericParam] | None = None,
    ) -> HirExpression:
        """Converts operator argument expressions."""
        ...

    def function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Checks whether the function has class-constrained parameters."""
        ...

    def infer_operator_function_with_owner(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """Infers an operator function with an owner."""
        ...

    def monomorphize_operator_class_constraints(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """Specializes class-constrained parameters of an operator."""
        ...

    def class_interface_target_has_surface(self, typ: HirType) -> bool:
        """Checks whether a class/interface target has an operator surface."""
        ...


@dataclass(slots=True)
class OperatorInferenceAnalyzer:
    """Resolution and argument completion for class operator overloads."""

    host: OperatorInferenceHost

    _OPERATOR_METHODS: dict[str, str] = field(
        default_factory=lambda: {
            "+": "__add__",
            "-": "__sub__",
            "*": "__mul__",
            "/": "__div__",
            "//": "__truncdiv__",
            "%": "__mod__",
            "&": "__and__",
            "|": "__or__",
            "^": "__xor__",
            "<<": "__lshift__",
            ">>": "__rshift__",
            "==": "__eq__",
            "!=": "__ne__",
            "<": "__lt__",
            "<=": "__le__",
            ">": "__gt__",
            ">=": "__ge__",
        }
    )

    def _normalize_type(self, typ: HirType | None) -> HirType:
        """Returns the non-null type required for operator resolution."""

        resolved = self.host.resolve_operator_type(typ)
        if resolved is None:
            raise self.host.type_error_cls("operator operand has no resolved type")
        return resolved

    def resolve_overload(self, expr: HirBinOp) -> HirFunction | None:
        """Resolves the class special method and writes operator metadata."""

        method_name = self.method_name(expr.op)
        if method_name is None:
            return None

        left_type = self.host.resolve_operator_type(expr.left.resolved_type)
        cls = self.class_for_receiver(left_type)
        if cls is None:
            return None
        overloads = lookup_method_overloads(cls, method_name, self.host.operator_classes)
        if overloads is None:
            raise self.host.type_error_cls(
                f"Class {cls.name} does not define {method_name} for operator {expr.op}"
            )
        right_type = expr.right.resolved_type
        if right_type is None:
            self.host.infer_operator_expr(expr.right)
            right_type = expr.right.resolved_type
        if right_type is None:
            raise self.host.type_error_cls(
                f"Operator operand {expr.op} has no resolved type"
            )
        selected = overloads.resolve(
            [right_type],
            {},
            resolve_type=self._normalize_type,
            check_assignable=self.host.check_operator_assignable,
            skip_self=True,
            arg_exprs=[expr.right],
        )
        if selected is None:
            raise self.host.type_error_cls(
                f"No overload of {cls.name}.{method_name} matches operator {expr.op}"
            )

        if self.overload_has_closed_class_params(selected, [expr.right]):
            selected.specialization.mark_instance(
                FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER
            )
            self.host.infer_operator_function_with_owner(selected, cls)
        elif self.host.function_has_class_constraint_params(selected, skip_self=True):
            selected = (
                self.host.monomorphize_operator_class_constraints(
                    selected,
                    [expr.right],
                    {},
                    skip_self=True,
                    owner_class=cls,
                )
                or selected
            )
            self.host.infer_operator_function_with_owner(selected, cls)

        expr.resolved_operator_function = selected
        expr.operator_arguments = self.complete_args(expr, selected)
        result_type = (
            self._normalize_type(selected.return_type)
            if selected.return_type is not None
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        if expr.op in ("==", "!=", "<", "<=", ">", ">="):
            self.host.check_operator_assignable(
                HirPrimitiveType(kind=PrimitiveKind.BOOL), result_type
            )
        return selected

    def complete_args(
        self, expr: HirBinOp, func: HirFunction
    ) -> list[HirExpression]:
        """Completes explicit operands and default arguments for the operator."""

        param_offset = 1 if func.params and func.params[0].name == "self" else 0
        params = [
            param
            for param in self.host.callable_params(func, param_offset=param_offset)
            if not param.is_args and not param.is_kwargs
        ]
        if not params:
            raise self.host.type_error_cls(
                f"Operator method {func.name} must accept an operand"
            )
        completed = [
            self.host.coerce_operator_argument_for_param(
                expr.right, params[0], generic_params=func.generic_params
            )
        ]
        for param in params[1:]:
            if param.default is None:
                break
            completed.append(
                self.host.coerce_operator_argument_for_param(
                    param.default, param, generic_params=func.generic_params
                )
            )
        return completed

    def overload_has_closed_class_params(
        self, func: HirFunction, args: list[HirExpression]
    ) -> bool:
        """Checks whether the operator parameters are already closed to a concrete class."""

        params = (
            func.params[1:]
            if func.params and func.params[0].name == "self"
            else func.params
        )
        params = [
            param for param in params if not param.is_args and not param.is_kwargs
        ]
        found = False
        for param, arg in zip(params, args):
            if param.type_annotation is None:
                continue
            annotation = self._normalize_type(param.type_annotation)
            if not isinstance(annotation, HirUnresolvedType):
                if self.host.class_interface_target_has_surface(annotation):
                    return False
                continue
            if annotation.name not in self.host.operator_classes:
                continue
            target_cls = self.host.operator_classes[annotation.name]
            if (
                target_cls.provenance.is_std_prelude
                or target_cls.provenance.origin_module_name == "std"
            ) and target_cls.name in {"str", "slice"}:
                continue
            if arg.resolved_type is None:
                self.host.infer_operator_expr(arg)
            arg_type = self._normalize_type(arg.resolved_type)
            if not isinstance(arg_type, HirUnresolvedType):
                return False
            if arg_type.name != annotation.name:
                return False
            found = True
        return found

    def class_for_receiver(self, typ: HirType | None) -> HirClass | None:
        """Looks up a class by resolved receiver type."""

        resolved = self.host.resolve_operator_type(typ)
        if isinstance(resolved, HirUnresolvedType):
            return self.host.operator_classes.get(resolved.name)
        return None

    def method_name(self, op: str) -> str | None:
        """Returns the special method name corresponding to the operator."""

        return self._OPERATOR_METHODS.get(op)
