"""TypeFlow expression dispatch responsibilities."""

from __future__ import annotations

from collections.abc import Callable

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
    """Minimal host collaboration contract required for expression dispatch."""

    def infer_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue:
        """Infer the abstract value of an expression."""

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

    def _infer_access_expression(
        self, expr: Expr, env: TypeEnv
    ) -> AbstractValue | None: ...


def _infer_name_expression(
    expr: Name,
    env: TypeEnv,
    *,
    static_function_value: Callable[[str], AbstractValue | None],
    reject_deallocated: Callable[[AbstractValue, TypeEnv, str], AbstractValue],
) -> AbstractValue:
    """Infer a name read and apply initialization, deletion, and move constraints."""

    binding = env.lookup(expr.name)
    if binding is None or not binding.initialized:
        function_value = static_function_value(expr.name)
        if function_value is not None:
            return function_value
        raise TypeFlowError(f"name '{expr.name}' is not definitely initialized")
    if binding.deleted:
        raise TypeFlowError(f"ref variable {expr.name} has already been deleted")
    if binding.moved:
        raise TypeFlowError(f"binding '{expr.name}' has been moved")
    return reject_deallocated(binding.value, env, f"name '{expr.name}'")


def _infer_type_literal_expression(
    expr: TypeLiteral,
    *,
    resolve_annotation: Callable[[str | None], str | None],
    check_type_visible: Callable[[object], None],
    closed_type_name: Callable[..., str],
) -> AbstractValue:
    """Resolve a type literal and construct its type value."""

    resolved = resolve_annotation(expr.type_name)
    if resolved is None:
        raise TypeFlowError(f"unknown type annotation '{expr.type_name}'")
    check_type_visible(parse_type(resolved))
    resolved = closed_type_name(resolved)
    return AbstractValue.of_type(
        f"type[{resolved}]",
        const_value=resolved,
        origin=f"type literal {resolved}",
    )


def _infer_new_object_expression(
    expr: NewObject,
    env: TypeEnv,
    *,
    infer_expr: Callable[[Expr, TypeEnv], AbstractValue],
    infer_call_args: Callable[..., tuple[list[AbstractValue], list[Expr]]],
    infer_kwarg_unpacks: Callable[..., tuple[tuple[str, AbstractValue], ...]],
    kwarg_unpack_exprs: Callable[..., tuple[tuple[str, Expr], ...]],
    infer_new_object: Callable[..., AbstractValue],
) -> AbstractValue:
    """Prepare arguments for a new expression and delegate to the constructor collaborator."""

    args, arg_exprs = infer_call_args(expr.args, env)
    kwargs = tuple((name, infer_expr(value, env)) for name, value in expr.kwargs)
    kwarg_exprs = tuple(expr.kwargs)
    kwargs = (*kwargs, *infer_kwarg_unpacks(expr.kwarg_unpacks, env))
    kwarg_exprs = (*kwarg_exprs, *kwarg_unpack_exprs(expr.kwarg_unpacks, env))
    return infer_new_object(expr, args, kwargs, env, tuple(arg_exprs), kwarg_exprs)


def _infer_call_expression(
    expr: Call,
    env: TypeEnv,
    *,
    infer_expr: Callable[[Expr, TypeEnv], AbstractValue],
    infer_call_args: Callable[..., tuple[list[AbstractValue], list[Expr]]],
    infer_kwarg_unpacks: Callable[..., tuple[tuple[str, AbstractValue], ...]],
    kwarg_unpack_exprs: Callable[..., tuple[tuple[str, Expr], ...]],
    infer_call_named: Callable[..., AbstractValue],
) -> AbstractValue:
    """Prepare arguments for a named call and delegate to the call collaborator."""

    args, arg_exprs = infer_call_args(expr.args, env)
    kwargs = tuple((name, infer_expr(value, env)) for name, value in expr.kwargs)
    kwarg_exprs = tuple(expr.kwargs)
    kwargs = (*kwargs, *infer_kwarg_unpacks(expr.kwarg_unpacks, env))
    kwarg_exprs = (*kwarg_exprs, *kwarg_unpack_exprs(expr.kwarg_unpacks, env))
    return infer_call_named(
        expr.name,
        args,
        kwargs,
        env,
        tuple(arg_exprs),
        kwarg_exprs,
        call_site=f"call:{id(expr)}",
    )


def _infer_literal_or_pattern_expression(
    expr: Expr,
    env: TypeEnv,
    *,
    infer_list_literal: Callable[..., AbstractValue],
    infer_array_literal: Callable[..., AbstractValue],
    infer_set_literal: Callable[..., AbstractValue],
    infer_tuple_literal: Callable[..., AbstractValue],
    infer_dict_literal: Callable[..., AbstractValue],
    infer_tuple_pattern: Callable[..., AbstractValue],
    infer_class_pattern: Callable[..., AbstractValue],
    infer_literal_pattern: Callable[..., AbstractValue],
    infer_lambda: Callable[..., AbstractValue],
    infer_local_function: Callable[..., AbstractValue],
) -> AbstractValue | None:
    """Handle stateless dispatch for literals, patterns, and lambda/local-function expressions."""

    if isinstance(expr, BoolLiteral):
        return AbstractValue.of_type("bool", const_value=expr.value, origin=str(expr))
    if isinstance(expr, ListLiteral):
        return infer_list_literal(expr, env)
    if isinstance(expr, ArrayLiteral):
        return infer_array_literal(expr, env)
    if isinstance(expr, SetLiteral):
        return infer_set_literal(expr, env)
    if isinstance(expr, TupleLiteral):
        return infer_tuple_literal(expr, env)
    if isinstance(expr, DictLiteral):
        return infer_dict_literal(expr, env)
    if isinstance(expr, TuplePatternMatch):
        return infer_tuple_pattern(expr, env)
    if isinstance(expr, ClassPatternMatch):
        return infer_class_pattern(expr, env)
    if isinstance(expr, LiteralPatternMatch):
        return infer_literal_pattern(expr, env)
    if isinstance(expr, LambdaExpr):
        return infer_lambda(expr, env)
    if isinstance(expr, LocalFunctionExpr):
        return infer_local_function(expr, env)
    if isinstance(expr, Literal):
        return AbstractValue.of_type(
            literal_type(expr.value), const_value=expr.value, origin=str(expr)
        )
    return None


def _infer_operator_expression(
    expr: BinOp | UnaryOp | ConditionalExpr,
    env: TypeEnv,
    *,
    infer_expr: Callable[[Expr, TypeEnv], AbstractValue],
    read_cref: Callable[[AbstractValue, TypeEnv], AbstractValue],
    read_ref_like: Callable[[AbstractValue, TypeEnv], AbstractValue],
    infer_short_circuit: Callable[..., AbstractValue],
    infer_binop: Callable[..., AbstractValue],
    infer_unary: Callable[..., AbstractValue],
    infer_conditional: Callable[..., AbstractValue],
) -> AbstractValue:
    """Dispatch binary, unary, and conditional expressions while preserving operand read order."""

    if isinstance(expr, ConditionalExpr):
        return infer_conditional(expr, env)
    if isinstance(expr, BinOp):
        if expr.op in {"and", "or"}:
            return infer_short_circuit(expr, env)
        left = read_cref(infer_expr(expr.left, env), env)
        right = read_cref(infer_expr(expr.right, env), env)
        if expr.op in {"in", "not in"}:
            right = read_ref_like(right, env)
        return infer_binop(expr.op, left, right, site_key=f"binop:{id(expr)}")
    operand = read_cref(infer_expr(expr.operand, env), env)
    return infer_unary(expr.op, operand)


class ExpressionDispatch:
    """Dispatch general expression inference entry points."""

    def _infer_access_expression(
        self: _ExpressionDispatchHost, expr: Expr, env: TypeEnv
    ) -> AbstractValue | None:
        infer_call_args = (
            # Cross-responsibility host contract.
            self._infer_call_args_and_exprs  # pyright: ignore[reportPrivateUsage]
        )
        infer_kwarg_unpacks = (
            # Cross-responsibility host contract.
            self._infer_kwarg_unpacks  # pyright: ignore[reportPrivateUsage]
        )
        kwarg_unpack_exprs = (
            # Cross-responsibility host contract.
            self._kwarg_unpack_exprs  # pyright: ignore[reportPrivateUsage]
        )
        infer_new_object = (
            # Cross-responsibility host contract.
            self._infer_new_object_with_values  # pyright: ignore[reportPrivateUsage]
        )
        infer_placement_new = (
            # Cross-responsibility host contract.
            self._infer_placement_new  # pyright: ignore[reportPrivateUsage]
        )
        infer_placement_array = (
            # Cross-responsibility host contract.
            self._infer_placement_array  # pyright: ignore[reportPrivateUsage]
        )
        infer_field_access = (
            # Cross-responsibility host contract.
            self._infer_field_access  # pyright: ignore[reportPrivateUsage]
        )
        infer_method_call = (
            # Cross-responsibility host contract.
            self._infer_method_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_index_access = (
            # Cross-responsibility host contract.
            self._infer_index_access  # pyright: ignore[reportPrivateUsage]
        )
        infer_slice = (
            # Cross-responsibility host contract.
            self._infer_slice_expr  # pyright: ignore[reportPrivateUsage]
        )
        infer_invoke = (
            # Cross-responsibility host contract.
            self._infer_invoke  # pyright: ignore[reportPrivateUsage]
        )
        infer_ref_of = (
            # Cross-responsibility host contract.
            self._infer_ref_of  # pyright: ignore[reportPrivateUsage]
        )
        infer_deref = (
            # Cross-responsibility host contract.
            self._infer_deref  # pyright: ignore[reportPrivateUsage]
        )
        static_function_value = (
            # Cross-responsibility host contract.
            self._static_function_value  # pyright: ignore[reportPrivateUsage]
        )
        reject_deallocated = (
            # Cross-responsibility host contract.
            self._reject_deallocated_region_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_type_of = (
            # Cross-responsibility host contract.
            self._infer_type_of  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        check_type_visible = (
            # Cross-responsibility host contract.
            self._check_type_visible  # pyright: ignore[reportPrivateUsage]
        )
        closed_type_name = (
            # Cross-responsibility host contract.
            self._closed_type_literal_name  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, NewObject):
            return _infer_new_object_expression(
                expr,
                env,
                infer_expr=self.infer_expr,
                infer_call_args=infer_call_args,
                infer_kwarg_unpacks=infer_kwarg_unpacks,
                kwarg_unpack_exprs=kwarg_unpack_exprs,
                infer_new_object=infer_new_object,
            )
        if isinstance(expr, PlacementNew):
            return infer_placement_new(expr, env)
        if isinstance(expr, PlacementArray):
            return infer_placement_array(expr, env)
        if isinstance(expr, FieldAccess):
            return infer_field_access(expr, env)
        if isinstance(expr, MethodCall):
            return infer_method_call(expr, env)
        if isinstance(expr, IndexAccess):
            return infer_index_access(expr, env)
        if isinstance(expr, SliceExpr):
            return infer_slice(expr, env)
        if isinstance(expr, Invoke):
            return infer_invoke(expr, env)
        if isinstance(expr, RefOf):
            return infer_ref_of(expr, env)
        if isinstance(expr, Deref):
            return infer_deref(expr, env)
        if isinstance(expr, Name):
            return _infer_name_expression(
                expr,
                env,
                static_function_value=static_function_value,
                reject_deallocated=reject_deallocated,
            )
        if isinstance(expr, Move):
            raise TypeFlowError("move expression requires statement context")
        if isinstance(expr, TypeOf):
            return infer_type_of(expr, env)
        if isinstance(expr, TypeLiteral):
            return _infer_type_literal_expression(
                expr,
                resolve_annotation=resolve_annotation,
                check_type_visible=check_type_visible,
                closed_type_name=closed_type_name,
            )
        return None

    def infer_expr(
        self: _ExpressionDispatchHost, expr: Expr, env: TypeEnv
    ) -> AbstractValue:
        """Provide TypeFlow infer_expr operations."""
        infer_variant = (
            # Cross-responsibility host contract.
            self._infer_variant_cons  # pyright: ignore[reportPrivateUsage]
        )
        infer_unsafe_cast = (
            # Cross-responsibility host contract.
            self._infer_unsafe_cast  # pyright: ignore[reportPrivateUsage]
        )
        infer_type_is = (
            # Cross-responsibility host contract.
            self._infer_type_is_expr  # pyright: ignore[reportPrivateUsage]
        )
        infer_has_attr = (
            # Cross-responsibility host contract.
            self._infer_has_attr  # pyright: ignore[reportPrivateUsage]
        )
        infer_isinstance = (
            # Cross-responsibility host contract.
            self._infer_isinstance_expr  # pyright: ignore[reportPrivateUsage]
        )
        infer_short_circuit = (
            # Cross-responsibility host contract.
            self._infer_short_circuit_boolop  # pyright: ignore[reportPrivateUsage]
        )
        read_cref = (
            # Cross-responsibility host contract.
            self._read_cref_value  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_binop = (
            # Cross-responsibility host contract.
            self._infer_binop  # pyright: ignore[reportPrivateUsage]
        )
        infer_unary = (
            # Cross-responsibility host contract.
            self._infer_unaryop  # pyright: ignore[reportPrivateUsage]
        )
        infer_conditional = (
            # Cross-responsibility host contract.
            self._infer_conditional_expr  # pyright: ignore[reportPrivateUsage]
        )
        infer_call_named = (
            # Cross-responsibility host contract.
            self._infer_call_named  # pyright: ignore[reportPrivateUsage]
        )
        if not env.reachable:
            return AbstractValue.bottom()
        literal_or_pattern = _infer_literal_or_pattern_expression(
            expr,
            env,
            # Cross-responsibility host contract.
            infer_list_literal=self._infer_list_literal,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            infer_array_literal=self._infer_array_literal,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            infer_set_literal=self._infer_set_literal,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            infer_tuple_literal=self._infer_tuple_literal,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            infer_dict_literal=self._infer_dict_literal,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            infer_tuple_pattern=self._infer_tuple_pattern_match,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            infer_class_pattern=self._infer_class_pattern_match,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            infer_literal_pattern=self._infer_literal_pattern_match,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            infer_lambda=self._infer_lambda,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            infer_local_function=self._infer_local_function,  # pyright: ignore[reportPrivateUsage]
        )
        if literal_or_pattern is not None:
            return literal_or_pattern
        # Narrow-responsibility collaborator
        access = self._infer_access_expression(expr, env)  # pyright: ignore[reportPrivateUsage]
        if access is not None:
            return access
        if isinstance(expr, VariantCons):
            return infer_variant(expr, self.infer_expr(expr.value, env))
        if isinstance(expr, UnsafeCast):
            return infer_unsafe_cast(expr, self.infer_expr(expr.value, env))
        if isinstance(expr, TypeIs):
            return infer_type_is(expr, self.infer_expr(expr.expr, env), env)
        if isinstance(expr, HasAttr):
            return infer_has_attr(expr, env)
        if isinstance(expr, IsInstance):
            return infer_isinstance(expr, self.infer_expr(expr.expr, env), env)
        if isinstance(expr, (BinOp, UnaryOp, ConditionalExpr)):
            return _infer_operator_expression(
                expr,
                env,
                infer_expr=self.infer_expr,
                read_cref=read_cref,
                read_ref_like=read_ref_like,
                infer_short_circuit=infer_short_circuit,
                infer_binop=infer_binop,
                infer_unary=infer_unary,
                infer_conditional=infer_conditional,
            )
        if isinstance(expr, Call):
            return _infer_call_expression(
                expr,
                env,
                infer_expr=self.infer_expr,
                # Cross-responsibility host contract.
                infer_call_args=self._infer_call_args_and_exprs,  # pyright: ignore[reportPrivateUsage]
                # Cross-responsibility host contract.
                infer_kwarg_unpacks=self._infer_kwarg_unpacks,  # pyright: ignore[reportPrivateUsage]
                # Cross-responsibility host contract.
                kwarg_unpack_exprs=self._kwarg_unpack_exprs,  # pyright: ignore[reportPrivateUsage]
                infer_call_named=infer_call_named,
            )
        raise TypeFlowError(f"unsupported expression: {expr!r}")
