"""EngineBindings 职责的第 11 个有界实现分片。"""

from __future__ import annotations

__all__: list[str] = []

from typeflow._engine_helpers import (
    _kwstar_value,
)
from typeflow._engine_model import (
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
    Name,
    NewObject,
    RefOf,
    SetLiteral,
    SliceExpr,
    StarArg,
    TupleLiteral,
    TuplePatternMatch,
    TypeEnv,
    TypeIs,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VariantCons,
)


class _EngineBindingsPart11:
    """保持原 TypeFlowEngine 私有方法契约的内聚分片。"""

    def _local_ref_targets_created_from_capture_expr(
        self,
        expr: Expr,
        captures: frozenset[str],
        env: TypeEnv,
        *,
        bound: set[str],
        globals_: set[str],
    ) -> frozenset[str]:
        if isinstance(expr, RefOf) and isinstance(expr.target, Name):
            name = expr.target.name
            if name in captures and name not in bound and name not in globals_:
                binding = env.lookup(name)
                if binding is not None and binding.scope == "local":
                    return frozenset({name})
        if isinstance(expr, LambdaExpr):
            return self._local_ref_targets_created_from_captures(
                expr.body,
                captures,
                env,
                bound=set(bound) | {param.name for param in expr.params},
                globals_=set(globals_),
            )
        if isinstance(expr, LocalFunctionExpr):
            return self._local_ref_targets_created_from_captures(
                expr.body,
                captures,
                env,
                bound=set(bound) | {expr.name, *(param.name for param in expr.params)},
                globals_=set(globals_),
            )
        return frozenset(
            target
            for child in self._expr_children(expr)
            for target in self._local_ref_targets_created_from_capture_expr(
                child,
                captures,
                env,
                bound=bound,
                globals_=globals_,
            )
        )

    def _expr_children(self, expr: Expr) -> tuple[Expr, ...]:
        if isinstance(expr, (ListLiteral, SetLiteral, TupleLiteral)):
            return expr.elements
        if isinstance(expr, ArrayLiteral):
            return expr.elements
        if isinstance(expr, DictLiteral):
            return tuple(part for entry in expr.entries for part in entry)
        if isinstance(expr, (IsInstance, TypeOf, TypeIs, HasAttr, VariantCons, UnsafeCast, StarArg, KwStarArg)):
            return (expr.expr,) if hasattr(expr, "expr") else (expr.value,)
        if isinstance(expr, BinOp):
            return (expr.left, expr.right)
        if isinstance(expr, UnaryOp):
            return (expr.operand,)
        if isinstance(expr, ConditionalExpr):
            return (expr.condition, expr.true_expr, expr.false_expr)
        if isinstance(expr, Call):
            return (*expr.args, *(value for _, value in expr.kwargs), *tuple(_kwstar_value(value) for value in expr.kwarg_unpacks))
        if isinstance(expr, Invoke):
            return (
                expr.callable_expr,
                *expr.args,
                *(value for _, value in expr.kwargs),
                *tuple(_kwstar_value(value) for value in expr.kwarg_unpacks),
            )
        if isinstance(expr, NewObject):
            return (*expr.args, *(value for _, value in expr.kwargs), *tuple(_kwstar_value(value) for value in expr.kwarg_unpacks))
        if isinstance(expr, FieldAccess):
            return (expr.receiver,)
        if isinstance(expr, MethodCall):
            return (
                expr.receiver,
                *expr.args,
                *(value for _, value in expr.kwargs),
                *tuple(_kwstar_value(value) for value in expr.kwarg_unpacks),
            )
        if isinstance(expr, IndexAccess):
            return (expr.receiver, expr.index)
        if isinstance(expr, SliceExpr):
            return tuple(part for part in (expr.start, expr.stop, expr.step) if part is not None)
        if isinstance(expr, RefOf):
            return (expr.target,)
        if isinstance(expr, Deref):
            return (expr.ref,)
        if isinstance(expr, TuplePatternMatch):
            return (expr.subject, *self._match_pattern_expr_children(expr.elements))
        if isinstance(expr, ClassPatternMatch):
            return (expr.subject, *self._match_pattern_expr_children((expr.pattern,)))
        if isinstance(expr, LiteralPatternMatch):
            return (expr.subject, expr.literal)
        if isinstance(expr, LambdaExpr):
            return ()
        if isinstance(expr, LocalFunctionExpr):
            return ()
        return ()

    def _match_pattern_expr_children(self, patterns: Iterable[MatchPattern]) -> tuple[Expr, ...]:
        children: list[Expr] = []
        for pattern in patterns:
            if pattern.literal is not None:
                children.append(pattern.literal)
            if pattern.elements:
                children.extend(self._match_pattern_expr_children(pattern.elements))
            if pattern.fields:
                children.extend(self._match_pattern_expr_children(field_pattern for _, field_pattern in pattern.fields))
        return tuple(children)

    def _lambda_contained_object_ids(self, captures: frozenset[str], env: TypeEnv) -> frozenset[str]:
        object_ids: set[str] = set()
        for name in captures:
            binding = env.lookup(name)
            if binding is None or not binding.initialized or binding.deleted or binding.moved:
                continue
            object_ids.update(env.value_contained_object_ids(binding.value))
        return frozenset(object_ids)
