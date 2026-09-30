"""TypeFlow expression dispatch responsibilities."""

from __future__ import annotations

__all__ = ["ExpressionDispatch"]

from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    literal_type,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    ArrayLiteral,
    BinOp,
    BoolLiteral,
    Call,
    ClassPatternMatch,
    ConditionalExpr,
    Deref,
    DictLiteral,
    Expr,
    FieldAccess,
    HasAttr,
    IndexAccess,
    Invoke,
    IsInstance,
    LambdaExpr,
    ListLiteral,
    Literal,
    LiteralPatternMatch,
    LocalFunctionExpr,
    MethodCall,
    Move,
    Name,
    NewObject,
    PlacementArray,
    PlacementNew,
    RefOf,
    SetLiteral,
    SliceExpr,
    TupleLiteral,
    TuplePatternMatch,
    TypeIs,
    TypeLiteral,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VariantCons,
)
from typeflow.types import parse_type


class _ExpressionDispatchHost(Protocol):
    """表达式分派所需的最小宿主协作契约。"""

    def infer_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue:
        """推导表达式的抽象值。"""

        ...

    def _infer_list_literal(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_array_literal(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_set_literal(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_tuple_literal(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_dict_literal(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_tuple_pattern_match(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_class_pattern_match(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_literal_pattern_match(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_lambda(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_local_function(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_call_args_and_exprs(
        self, *args: object, **kwargs: object
    ) -> tuple[list[AbstractValue], list[Expr]]: ...

    def _infer_kwarg_unpacks(
        self, *args: object, **kwargs: object
    ) -> tuple[tuple[str, AbstractValue], ...]: ...

    def _kwarg_unpack_exprs(
        self, *args: object, **kwargs: object
    ) -> tuple[tuple[str, Expr], ...]: ...

    def _infer_new_object_with_values(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_placement_new(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_placement_array(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_field_access(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_method_call(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_index_access(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_slice_expr(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_invoke(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_ref_of(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_deref(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _static_function_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _reject_deallocated_region_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_type_of(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _resolve_annotation(self, annotation: str | None) -> str | None: ...

    def _check_type_visible(self, *args: object, **kwargs: object) -> None: ...

    def _closed_type_literal_name(self, *args: object, **kwargs: object) -> str: ...

    def _infer_variant_cons(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_unsafe_cast(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_type_is_expr(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_has_attr(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_isinstance_expr(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_short_circuit_boolop(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _read_cref_value(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _read_ref_like_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_binop(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_unaryop(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_conditional_expr(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_call_named(self, *args: object, **kwargs: object) -> AbstractValue: ...


class ExpressionDispatch:
    """分派通用表达式推导入口。"""

    def infer_expr(
        self: _ExpressionDispatchHost, expr: Expr, env: TypeEnv
    ) -> AbstractValue:
        """提供 TypeFlow 的 infer_expr 操作。"""
        if not env.reachable:
            return AbstractValue.bottom()
        if isinstance(expr, BoolLiteral):
            return AbstractValue.of_type(
                "bool", const_value=expr.value, origin=str(expr)
            )
        if isinstance(expr, ListLiteral):
            return self._infer_list_literal(expr, env)
        if isinstance(expr, ArrayLiteral):
            return self._infer_array_literal(expr, env)
        if isinstance(expr, SetLiteral):
            return self._infer_set_literal(expr, env)
        if isinstance(expr, TupleLiteral):
            return self._infer_tuple_literal(expr, env)
        if isinstance(expr, DictLiteral):
            return self._infer_dict_literal(expr, env)
        if isinstance(expr, TuplePatternMatch):
            return self._infer_tuple_pattern_match(expr, env)
        if isinstance(expr, ClassPatternMatch):
            return self._infer_class_pattern_match(expr, env)
        if isinstance(expr, LiteralPatternMatch):
            return self._infer_literal_pattern_match(expr, env)
        if isinstance(expr, LambdaExpr):
            return self._infer_lambda(expr, env)
        if isinstance(expr, LocalFunctionExpr):
            return self._infer_local_function(expr, env)
        if isinstance(expr, Literal):
            return AbstractValue.of_type(
                literal_type(expr.value), const_value=expr.value, origin=str(expr)
            )
        if isinstance(expr, NewObject):
            args, arg_exprs = self._infer_call_args_and_exprs(expr.args, env)
            kwargs = tuple(
                (name, self.infer_expr(value, env)) for name, value in expr.kwargs
            )
            kwarg_exprs = tuple(expr.kwargs)
            kwargs = (*kwargs, *self._infer_kwarg_unpacks(expr.kwarg_unpacks, env))
            kwarg_exprs = (
                *kwarg_exprs,
                *self._kwarg_unpack_exprs(expr.kwarg_unpacks, env),
            )
            return self._infer_new_object_with_values(
                expr, args, kwargs, env, tuple(arg_exprs), kwarg_exprs
            )
        if isinstance(expr, PlacementNew):
            return self._infer_placement_new(expr, env)
        if isinstance(expr, PlacementArray):
            return self._infer_placement_array(expr, env)
        if isinstance(expr, FieldAccess):
            return self._infer_field_access(expr, env)
        if isinstance(expr, MethodCall):
            return self._infer_method_call(expr, env)
        if isinstance(expr, IndexAccess):
            return self._infer_index_access(expr, env)
        if isinstance(expr, SliceExpr):
            return self._infer_slice_expr(expr, env)
        if isinstance(expr, Invoke):
            return self._infer_invoke(expr, env)
        if isinstance(expr, RefOf):
            return self._infer_ref_of(expr, env)
        if isinstance(expr, Deref):
            return self._infer_deref(expr, env)
        if isinstance(expr, Name):
            binding = env.lookup(expr.name)
            if binding is None or not binding.initialized:
                function_value = self._static_function_value(expr.name)
                if function_value is not None:
                    return function_value
                raise TypeFlowError(f"name '{expr.name}' is not definitely initialized")
            if binding.deleted:
                raise TypeFlowError(
                    f"ref variable {expr.name} has already been deleted"
                )
            if binding.moved:
                raise TypeFlowError(f"binding '{expr.name}' has been moved")
            return self._reject_deallocated_region_value(
                binding.value, env, f"name '{expr.name}'"
            )
        if isinstance(expr, Move):
            raise TypeFlowError("move expression requires statement context")
        if isinstance(expr, TypeOf):
            return self._infer_type_of(expr, env)
        if isinstance(expr, TypeLiteral):
            resolved = self._resolve_annotation(expr.type_name)
            if resolved is None:
                raise TypeFlowError(f"unknown type annotation '{expr.type_name}'")
            self._check_type_visible(parse_type(resolved))
            resolved = self._closed_type_literal_name(resolved)
            return AbstractValue.of_type(
                f"type[{resolved}]",
                const_value=resolved,
                origin=f"type literal {resolved}",
            )
        if isinstance(expr, VariantCons):
            return self._infer_variant_cons(expr, self.infer_expr(expr.value, env))
        if isinstance(expr, UnsafeCast):
            return self._infer_unsafe_cast(expr, self.infer_expr(expr.value, env))
        if isinstance(expr, TypeIs):
            return self._infer_type_is_expr(expr, self.infer_expr(expr.expr, env), env)
        if isinstance(expr, HasAttr):
            return self._infer_has_attr(expr, env)
        if isinstance(expr, IsInstance):
            return self._infer_isinstance_expr(
                expr, self.infer_expr(expr.expr, env), env
            )
        if isinstance(expr, BinOp):
            if expr.op in {"and", "or"}:
                return self._infer_short_circuit_boolop(expr, env)
            left = self.infer_expr(expr.left, env)
            right = self.infer_expr(expr.right, env)
            left = self._read_cref_value(left, env)
            right = self._read_cref_value(right, env)
            if expr.op in {"in", "not in"}:
                right = self._read_ref_like_value(right, env)
            return self._infer_binop(expr.op, left, right, site_key=f"binop:{id(expr)}")
        if isinstance(expr, UnaryOp):
            operand = self.infer_expr(expr.operand, env)
            operand = self._read_cref_value(operand, env)
            return self._infer_unaryop(expr.op, operand)
        if isinstance(expr, ConditionalExpr):
            return self._infer_conditional_expr(expr, env)
        if isinstance(expr, Call):
            args, arg_exprs = self._infer_call_args_and_exprs(expr.args, env)
            kwargs = tuple(
                (name, self.infer_expr(value, env)) for name, value in expr.kwargs
            )
            kwarg_exprs = tuple(expr.kwargs)
            kwargs = (*kwargs, *self._infer_kwarg_unpacks(expr.kwarg_unpacks, env))
            kwarg_exprs = (
                *kwarg_exprs,
                *self._kwarg_unpack_exprs(expr.kwarg_unpacks, env),
            )
            return self._infer_call_named(
                expr.name,
                args,
                kwargs,
                env,
                tuple(arg_exprs),
                kwarg_exprs,
                call_site=f"call:{id(expr)}",
            )
        raise TypeFlowError(f"unsupported expression: {expr!r}")
