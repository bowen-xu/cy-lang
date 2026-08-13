"""EngineBindings 职责的第 12 个有界实现分片。"""

from __future__ import annotations

__all__: list[str] = []

from typeflow._engine_helpers import (
    _kwstar_value,
)
from typeflow._engine_model import (
    AbstractValue,
    ArrayLiteral,
    BinOp,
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
    Iterable,
    KwStarArg,
    LambdaExpr,
    ListLiteral,
    LiteralPatternMatch,
    LocalFunctionExpr,
    MatchPattern,
    MethodCall,
    Move,
    Name,
    NewObject,
    RefOf,
    SetLiteral,
    SliceExpr,
    StarArg,
    TupleLiteral,
    TuplePatternMatch,
    TypeEnv,
    TypeFlowError,
    TypeIs,
    TypeKey,
    TypeKind,
    TypeOf,
    TypeSet,
    UnaryOp,
    UnsafeCast,
    VariantCons,
)


class _EngineBindingsPart12:
    """保持原 TypeFlowEngine 私有方法契约的内聚分片。"""

    def _free_names_in_expr(self, expr: Expr, *, bound: set[str], globals_: set[str]) -> set[str]:
        if isinstance(expr, Name):
            return {expr.name} if expr.name not in bound and expr.name not in globals_ else set()
        if isinstance(expr, Move):
            return self._free_names_in_expr(expr.target, bound=bound, globals_=globals_)
        if isinstance(expr, LambdaExpr):
            nested_bound = set(bound) | {param.name for param in expr.params}
            return self._free_names_in_stmts(expr.body, bound=nested_bound, globals_=set(globals_))
        if isinstance(expr, LocalFunctionExpr):
            nested_bound = set(bound) | {expr.name} | {param.name for param in expr.params}
            return self._free_names_in_stmts(expr.body, bound=nested_bound, globals_=set(globals_))
        if isinstance(expr, (ListLiteral, SetLiteral, TupleLiteral)):
            return set().union(*(self._free_names_in_expr(item, bound=bound, globals_=globals_) for item in expr.elements))
        if isinstance(expr, ArrayLiteral):
            return set().union(*(self._free_names_in_expr(item, bound=bound, globals_=globals_) for item in expr.elements))
        if isinstance(expr, DictLiteral):
            free: set[str] = set()
            for key, value in expr.entries:
                free.update(self._free_names_in_expr(key, bound=bound, globals_=globals_))
                free.update(self._free_names_in_expr(value, bound=bound, globals_=globals_))
            return free
        if isinstance(expr, (IsInstance, TypeOf, TypeIs, HasAttr)):
            return self._free_names_in_expr(expr.expr, bound=bound, globals_=globals_)
        if isinstance(expr, VariantCons):
            return self._free_names_in_expr(expr.value, bound=bound, globals_=globals_)
        if isinstance(expr, UnsafeCast):
            return self._free_names_in_expr(expr.value, bound=bound, globals_=globals_)
        if isinstance(expr, BinOp):
            return self._free_names_in_expr(expr.left, bound=bound, globals_=globals_) | self._free_names_in_expr(expr.right, bound=bound, globals_=globals_)
        if isinstance(expr, UnaryOp):
            return self._free_names_in_expr(expr.operand, bound=bound, globals_=globals_)
        if isinstance(expr, ConditionalExpr):
            return (
                self._free_names_in_expr(expr.condition, bound=bound, globals_=globals_)
                | self._free_names_in_expr(expr.true_expr, bound=bound, globals_=globals_)
                | self._free_names_in_expr(expr.false_expr, bound=bound, globals_=globals_)
            )
        if isinstance(expr, Call):
            return self._free_names_in_call_parts(expr.args, expr.kwargs, expr.kwarg_unpacks, bound=bound, globals_=globals_)
        if isinstance(expr, StarArg):
            return self._free_names_in_expr(expr.value, bound=bound, globals_=globals_)
        if isinstance(expr, KwStarArg):
            return self._free_names_in_expr(expr.value, bound=bound, globals_=globals_)
        if isinstance(expr, Invoke):
            return self._free_names_in_expr(expr.callable_expr, bound=bound, globals_=globals_) | self._free_names_in_call_parts(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                bound=bound,
                globals_=globals_,
            )
        if isinstance(expr, NewObject):
            return self._free_names_in_call_parts(expr.args, expr.kwargs, expr.kwarg_unpacks, bound=bound, globals_=globals_)
        if isinstance(expr, FieldAccess):
            return self._free_names_in_expr(expr.receiver, bound=bound, globals_=globals_)
        if isinstance(expr, MethodCall):
            return self._free_names_in_expr(expr.receiver, bound=bound, globals_=globals_) | self._free_names_in_call_parts(
                expr.args, expr.kwargs, expr.kwarg_unpacks, bound=bound, globals_=globals_
            )
        if isinstance(expr, IndexAccess):
            return self._free_names_in_expr(expr.receiver, bound=bound, globals_=globals_) | self._free_names_in_expr(expr.index, bound=bound, globals_=globals_)
        if isinstance(expr, SliceExpr):
            parts = [part for part in (expr.start, expr.stop, expr.step) if part is not None]
            return set().union(*(self._free_names_in_expr(part, bound=bound, globals_=globals_) for part in parts))
        if isinstance(expr, RefOf):
            return self._free_names_in_expr(expr.target, bound=bound, globals_=globals_)
        if isinstance(expr, Deref):
            return self._free_names_in_expr(expr.ref, bound=bound, globals_=globals_)
        if isinstance(expr, TuplePatternMatch):
            return self._free_names_in_expr(expr.subject, bound=bound, globals_=globals_) | self._free_names_in_match_patterns(
                expr.elements,
                bound=bound,
                globals_=globals_,
            )
        if isinstance(expr, ClassPatternMatch):
            return self._free_names_in_expr(expr.subject, bound=bound, globals_=globals_) | self._free_names_in_match_patterns(
                (expr.pattern,),
                bound=bound,
                globals_=globals_,
            )
        if isinstance(expr, LiteralPatternMatch):
            return self._free_names_in_expr(expr.subject, bound=bound, globals_=globals_) | self._free_names_in_expr(expr.literal, bound=bound, globals_=globals_)
        return set()

    def _free_names_in_match_patterns(self, patterns: Iterable[MatchPattern], *, bound: set[str], globals_: set[str]) -> set[str]:
        free: set[str] = set()
        for pattern in patterns:
            if pattern.kind == "literal" and pattern.literal is not None:
                free.update(self._free_names_in_expr(pattern.literal, bound=bound, globals_=globals_))
            if pattern.elements:
                free.update(self._free_names_in_match_patterns(pattern.elements, bound=bound, globals_=globals_))
            if pattern.fields:
                free.update(
                    self._free_names_in_match_patterns(
                        (field_pattern for _, field_pattern in pattern.fields),
                        bound=bound,
                        globals_=globals_,
                    )
                )
        return free

    def _free_names_in_call_parts(
        self,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        kwarg_unpacks: tuple[Expr, ...],
        *,
        bound: set[str],
        globals_: set[str],
    ) -> set[str]:
        free: set[str] = set()
        for arg in args:
            free.update(self._free_names_in_expr(arg, bound=bound, globals_=globals_))
        for _, value in kwargs:
            free.update(self._free_names_in_expr(value, bound=bound, globals_=globals_))
        for value in kwarg_unpacks:
            free.update(self._free_names_in_expr(_kwstar_value(value), bound=bound, globals_=globals_))
        return free

    def _infer_invoke(self, expr: Invoke, env: TypeEnv) -> AbstractValue:
        callable_value = self.infer_expr(expr.callable_expr, env)
        args, arg_exprs = self._infer_call_args_and_exprs(expr.args, env)
        kwargs = tuple((name, self.infer_expr(value, env)) for name, value in expr.kwargs)
        kwarg_exprs = tuple(expr.kwargs)
        kwargs = (*kwargs, *self._infer_kwarg_unpacks(expr.kwarg_unpacks, env))
        kwarg_exprs = (*kwarg_exprs, *self._kwarg_unpack_exprs(expr.kwarg_unpacks, env))
        return self._infer_invoke_with_values(
            callable_value,
            args,
            tuple(arg_exprs),
            env,
            kwargs,
            kwarg_exprs,
            call_site=f"invoke:{id(expr)}",
        )

    def _infer_invoke_with_values(
        self,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        env: TypeEnv | None = None,
        kwargs: tuple[tuple[str, AbstractValue], ...] = (),
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        *,
        call_site: str | None = None,
        expected_return: str | None = None,
    ) -> AbstractValue:
        invalid_members = self._non_callable_invoke_members(callable_value)
        if invalid_members:
            raise TypeFlowError(
                f"invoke is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid_members))}"
            )
        if self._is_type_object_value(callable_value):
            return self._infer_type_object_call_named(
                self._type_object_value_name(callable_value),
                callable_value,
                args,
                kwargs,
                env or TypeEnv(),
                arg_exprs,
                kwarg_exprs,
                call_site=call_site,
            )
        if callable_value.type_set.is_top and self.policy.unknown_external_calls == "allow":
            return AbstractValue.unknown(origin="invoke")
        if callable_value.callable_ids:
            result = AbstractValue.bottom()
            invalid = False
            missing_definition = False
            for callable_id in sorted(callable_value.callable_ids):
                lambda_def = self._lambda_defs.get(callable_id)
                if lambda_def is None:
                    missing_definition = True
                    continue
                function, captured_env = lambda_def
                ordered = self._complete_call_args(function.params, args, kwargs, env or TypeEnv())
                ordered_exprs = (
                    self._complete_call_exprs(function.params, arg_exprs, kwarg_exprs)
                    if arg_exprs is not None
                    else None
                )
                if ordered is None or (arg_exprs is not None and ordered_exprs is None):
                    invalid = True
                    continue
                result = result.join(
                    self._infer_callable_candidate(
                        function,
                        captured_env,
                        ordered,
                        ordered_exprs,
                        env,
                        materialization_site=call_site,
                    ),
                    max_members=self.max_variant_members,
                )
            if missing_definition:
                if kwargs:
                    raise TypeFlowError("callable storage invoke does not accept keyword arguments")
                result = result.join(
                    self._infer_callable_storage(
                        callable_value,
                        args,
                        arg_exprs,
                        env,
                        expected_return=expected_return,
                    ),
                    max_members=self.max_variant_members,
                )
            if result.type_set.is_bottom and invalid:
                arg_types = ", ".join(
                    [arg.type_set.to_storage_type() for arg in args]
                    + [f"{name}={arg.type_set.to_storage_type()}" for name, arg in kwargs]
                )
                raise TypeFlowError(f"callable invoke does not accept argument type(s): {arg_types}")
            type_object_result = self._infer_mixed_type_object_invoke_members(
                callable_value,
                args,
                kwargs,
                env or TypeEnv(),
                arg_exprs,
                kwarg_exprs,
                call_site=call_site,
            )
            return result.join(type_object_result, max_members=self.max_variant_members)
        type_object_result = self._infer_mixed_type_object_invoke_members(
            callable_value,
            args,
            kwargs,
            env or TypeEnv(),
            arg_exprs,
            kwarg_exprs,
            call_site=call_site,
        )
        if kwargs:
            raise TypeFlowError("callable storage invoke does not accept keyword arguments")
        return self._infer_callable_storage(
            callable_value,
            args,
            arg_exprs,
            env,
            expected_return=expected_return,
        ).join(
            type_object_result,
            max_members=self.max_variant_members,
        )

    def _invoke_expected_annotations(
        self,
        callable_value: AbstractValue,
        expr: Invoke,
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        positional_count = self._projected_positional_arg_count(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if positional_count is None or projected_kwargs is None:
            return None, None
        if callable_value.type_set.is_top or callable_value.type_set.is_bottom:
            return None, None
        if self._is_type_object_value(callable_value):
            return self._type_object_constructor_expected_annotations_for_value(
                self._type_object_value_name(callable_value),
                callable_value,
                expr.args,
                projected_kwargs,
                env,
                expected_return=expected_return,
            )
        callable_ids = tuple(sorted(callable_value.callable_ids))
        if callable_ids:
            if len(callable_ids) != 1:
                return None, None
            lambda_def = self._lambda_defs.get(callable_ids[0])
            if lambda_def is None:
                return None, None
            function, _ = lambda_def
            expected = self._call_layout_expected_annotations(
                function,
                function.params,
                positional_count,
                projected_kwargs,
                args=expr.args,
                env=env,
                expected_return=expected_return,
            )
            return expected if expected is not None else (None, None)
        members = self._callable_signature_members(callable_value)
        if projected_kwargs:
            return None, None
        if len(members) != 1:
            return None, None
        signature = members[0]
        if signature.kind != TypeKind.CALLABLE or not signature.args:
            return None, None
        params = signature.args[:-1]
        if len(params) != positional_count:
            return None, None
        bindings: dict[str, TypeSet] = {}
        return_type = signature.args[-1]
        if expected_return is not None and self._callable_type_contains_generic(return_type):
            expected_members = TypeSet.from_iterable(self._annotation_members(expected_return))
            if not self._bind_callable_generic_annotation(return_type, expected_members, bindings):
                return None, None
        storage_bindings = {name: value.to_storage_type() for name, value in bindings.items()}
        positional: list[str | None] = []
        for param in params:
            expected_param = self._substitute_callable_type_key(param, storage_bindings) if storage_bindings else param
            if self._callable_type_contains_generic(expected_param):
                positional.append(None)
                continue
            positional.append(str(expected_param))
        return tuple(positional), {}

    def _non_callable_invoke_members(self, callable_value: AbstractValue) -> tuple[TypeKey, ...]:
        if callable_value.type_set.is_top or callable_value.type_set.is_bottom:
            return ()
        invalid: list[TypeKey] = []
        for typ in self._callable_signature_members(callable_value):
            if typ.kind not in {TypeKind.CALLABLE, TypeKind.TYPE_OBJECT}:
                invalid.append(typ)
        return tuple(dict.fromkeys(invalid))
