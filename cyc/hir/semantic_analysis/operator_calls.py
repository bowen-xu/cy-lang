"""Operator overload inference for class values."""

from typing import TYPE_CHECKING, ClassVar

from cyc.hir.call_resolution import lookup_method_overloads
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import (
    HirBinOp,
    HirClass,
    HirExpression,
    HirFunction,
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.operator_host import OperatorInferenceHost

    _OperatorInferenceHostBase = OperatorInferenceHost
else:

    class _OperatorInferenceHostBase:
        pass

__all__: list[str] = ["OperatorInferenceMixin"]


class OperatorInferenceMixin(_OperatorInferenceHostBase):
    """Resolve binary operators implemented by class special methods."""

    _OPERATOR_METHODS: ClassVar[dict[str, str]] = {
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

    def _resolve_operator_overload(self, expr: HirBinOp) -> HirFunction | None:
        method_name = self._operator_method_name(expr.op)
        if method_name is None:
            return None

        left_type = self._resolve_type(expr.left.resolved_type)
        cls = self._class_for_operator_receiver(left_type)
        if cls is None:
            return None

        overloads = lookup_method_overloads(cls, method_name, self._classes)
        if overloads is None:
            raise self._type_error_cls(
                f"Class {cls.name} does not define {method_name} for operator {expr.op}"
            )

        right_type = expr.right.resolved_type
        if right_type is None:
            self._infer_expr(expr.right)
            right_type = expr.right.resolved_type
        if right_type is None:
            raise self._type_error_cls(
                f"Operator operand {expr.op} has no resolved type"
            )
        selected = overloads.resolve(
            [right_type],
            {},
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
            arg_exprs=[expr.right],
        )
        if selected is None:
            raise self._type_error_cls(
                f"No overload of {cls.name}.{method_name} matches operator {expr.op}"
            )

        if self._operator_overload_has_closed_class_params(selected, [expr.right]):
            selected.specialization.mark_instance(
                FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER
            )
            self._infer_function_with_owner_class(selected, cls)
        elif self._function_has_class_constraint_params(selected, skip_self=True):
            selected = (
                self._monomorphize_class_constraint_params(
                    selected,
                    [expr.right],
                    {},
                    skip_self=True,
                    owner_class=cls,
                )
                or selected
            )
            self._infer_function_with_owner_class(selected, cls)

        expr.resolved_operator_function = selected
        expr.operator_arguments = self._complete_operator_args(expr, selected)
        result_type = (
            self._resolve_type(selected.return_type)
            if selected.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        if expr.op in ("==", "!=", "<", "<=", ">", ">="):
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.BOOL), result_type
            )
        return selected

    def _complete_operator_args(
        self, expr: HirBinOp, func: HirFunction
    ) -> list[HirExpression]:
        param_offset = 1 if func.params and func.params[0].name == "self" else 0
        params = [
            p
            for p in self._callable_params(func, param_offset=param_offset)
            if not p.is_args and not p.is_kwargs
        ]
        if not params:
            raise self._type_error_cls(
                f"Operator method {func.name} must accept an operand"
            )

        completed = [
            self._coerce_argument_for_param(
                expr.right, params[0], generic_params=func.generic_params
            )
        ]
        for param in params[1:]:
            if param.default is None:
                break
            completed.append(
                self._coerce_argument_for_param(
                    param.default, param, generic_params=func.generic_params
                )
            )
        return completed

    def _operator_overload_has_closed_class_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
    ) -> bool:
        """Treat fixed concrete class operator operands as direct method bodies.

        The generic class-constraint machinery is still needed for interface-like
        class surfaces, but `def __add__(self, other: Num)` is already closed:
        cloning it as a class-constraint instance only creates a duplicate symbol
        and can deep-copy the surrounding class graph.
        """
        params = (
            func.params[1:]
            if func.params and func.params[0].name == "self"
            else func.params
        )
        params = [
            param for param in params if not param.is_args and not param.is_kwargs
        ]
        found_closed_class_param = False
        for param, arg in zip(params, args):
            if param.type_annotation is None:
                continue
            annotation = self._resolve_type(param.type_annotation)
            if not isinstance(annotation, HirUnresolvedType):
                if self._class_interface_target_has_surface(annotation):
                    return False
                continue
            if annotation.name not in self._classes:
                continue
            target_cls = self._classes[annotation.name]
            if (
                target_cls.provenance.is_std_prelude
                or target_cls.provenance.origin_module_name == "std"
            ) and target_cls.name in {
                "str",
                "slice",
            }:
                continue
            if arg.resolved_type is None:
                self._infer_expr(arg)
            arg_type = self._resolve_type(arg.resolved_type)
            if not isinstance(arg_type, HirUnresolvedType):
                return False
            if arg_type.name != annotation.name:
                return False
            found_closed_class_param = True
        return found_closed_class_param

    def _class_for_operator_receiver(self, typ: HirType | None) -> HirClass | None:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirUnresolvedType):
            return self._classes.get(typ.name)
        return None

    def _operator_method_name(self, op: str) -> str | None:
        return self._OPERATOR_METHODS.get(op)
