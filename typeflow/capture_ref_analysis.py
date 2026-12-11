"""Analyze captured local references newly created inside a closure body."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from typing import Protocol

from typeflow.free_name_analysis import bound_names_after_statement
from typeflow.model import (
    ArrayLiteral,
    Assign,
    BinOp,
    Call,
    ClassPatternMatch,
    ConditionalExpr,
    Del,
    Deref,
    DictLiteral,
    Escape,
    Expr,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    For,
    GlobalDecl,
    HasAttr,
    If,
    IndexAccess,
    IndexAssign,
    Invoke,
    IsInstance,
    KwStarArg,
    LambdaExpr,
    ListLiteral,
    LiteralPatternMatch,
    LocalFunctionExpr,
    Match,
    MatchCase,
    MatchPattern,
    MethodCall,
    Name,
    NewObject,
    NonlocalDecl,
    Raise,
    RefAssign,
    RefOf,
    Return,
    SetLiteral,
    SliceExpr,
    StarArg,
    Stmt,
    Try,
    TupleAssign,
    TupleLiteral,
    TuplePatternMatch,
    TypeIs,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VarDecl,
    VariantCons,
    While,
)

__all__: list[str] = ["local_ref_targets_created_by_capture"]


class _CaptureBinding(Protocol):
    """Binding fields actually read by capture analysis."""

    @property
    def scope(self) -> str:
        """Return the scope to which the binding belongs."""

        ...


def local_ref_targets_created_by_capture(
    statements: Sequence[Stmt],
    captures: frozenset[str],
    lookup_binding: Callable[[str], _CaptureBinding | None],
    *,
    bound: Iterable[str] = (),
    globals_: Iterable[str] = (),
) -> frozenset[str]:
    """Return captured local reference targets newly created via `ref` in a closure body.

    Args:
        statements: Closure statements to analyze.
        captures: Names captured by the closure from the enclosing environment.
        lookup_binding: Read-only lookup function for bindings in the captured environment by name.
        bound: Names already bound inside the closure before entering the statement sequence.
        globals_: Names explicitly declared as module globals.

    Returns:
        Enclosing local names directly targeted when the closure creates references.
    """

    return _targets_in_statements(
        statements,
        captures,
        lookup_binding,
        bound=set(bound),
        globals_=set(globals_),
    )


def _targets_in_statements(
    statements: Sequence[Stmt],
    captures: frozenset[str],
    lookup_binding: Callable[[str], _CaptureBinding | None],
    *,
    bound: set[str],
    globals_: set[str],
) -> frozenset[str]:
    targets: set[str] = set()
    current_bound = set(bound)
    current_globals = set(globals_)
    for statement in statements:
        if isinstance(statement, GlobalDecl):
            current_globals.update(statement.names)
            continue
        if isinstance(statement, NonlocalDecl):
            continue
        targets.update(
            _targets_in_statement(
                statement,
                captures,
                lookup_binding,
                bound=current_bound,
                globals_=current_globals,
            )
        )
        current_bound.update(bound_names_after_statement(statement))
    return frozenset(targets)


def _targets_in_statement(
    statement: Stmt,
    captures: frozenset[str],
    lookup_binding: Callable[[str], _CaptureBinding | None],
    *,
    bound: set[str],
    globals_: set[str],
) -> frozenset[str]:
    if isinstance(statement, Match):
        targets = set(
            _targets_in_expression(
                statement.subject,
                captures,
                lookup_binding,
                bound=bound,
                globals_=globals_,
            )
        )
        for case in statement.cases:
            case_bound = set(bound) | _match_case_bound_names(case)
            if case.guard is not None:
                targets.update(
                    _targets_in_expression(
                        case.guard,
                        captures,
                        lookup_binding,
                        bound=case_bound,
                        globals_=globals_,
                    )
                )
            targets.update(
                _targets_in_statements(
                    case.body,
                    captures,
                    lookup_binding,
                    bound=case_bound,
                    globals_=set(globals_),
                )
            )
        return frozenset(targets)

    expressions: tuple[Expr, ...] = ()
    nested: tuple[tuple[Sequence[Stmt], set[str]], ...] = ()
    if isinstance(statement, VarDecl):
        expressions = () if statement.initializer is None else (statement.initializer,)
    elif isinstance(statement, (Assign, TupleAssign)):
        expressions = (statement.value,)
    elif isinstance(statement, FieldAssign):
        expressions = (statement.receiver, statement.value)
    elif isinstance(statement, IndexAssign):
        expressions = (statement.receiver, statement.index, statement.value)
    elif isinstance(statement, RefAssign):
        expressions = (statement.ref, statement.value)
    elif isinstance(statement, Del):
        expressions = (statement.target,)
    elif isinstance(statement, Escape):
        expressions = (statement.value,)
    elif isinstance(statement, ExprStmt):
        expressions = (statement.expr,)
    elif isinstance(statement, If):
        expressions = (statement.condition,)
        nested = ((statement.then_body, set(bound)), (statement.else_body, set(bound)))
    elif isinstance(statement, While):
        expressions = (statement.condition,)
        nested = ((statement.body, set(bound)),)
    elif isinstance(statement, For):
        expressions = (statement.iterable,)
        loop_bound = set(bound) | set(bound_names_after_statement(statement))
        nested = ((statement.body, loop_bound),)
    elif isinstance(statement, Raise):
        expressions = () if statement.value is None else (statement.value,)
    elif isinstance(statement, Try):
        nested_items: list[tuple[Sequence[Stmt], set[str]]] = [
            (statement.try_body, set(bound))
        ]
        for handler in statement.handlers:
            handler_bound = set(bound)
            if handler.name is not None:
                handler_bound.add(handler.name)
            nested_items.append((handler.body, handler_bound))
        nested_items.append((statement.finally_body, set(bound)))
        nested = tuple(nested_items)
    elif isinstance(statement, Return):
        expressions = () if statement.value is None else (statement.value,)

    targets: set[str] = set()
    for expression in expressions:
        targets.update(
            _targets_in_expression(
                expression,
                captures,
                lookup_binding,
                bound=bound,
                globals_=globals_,
            )
        )
    for body, nested_bound in nested:
        targets.update(
            _targets_in_statements(
                body,
                captures,
                lookup_binding,
                bound=nested_bound,
                globals_=set(globals_),
            )
        )
    return frozenset(targets)


def _match_case_bound_names(case: MatchCase) -> set[str]:
    names: set[str] = set()
    if case.bind_name is not None:
        names.add(case.bind_name)
    if case.tuple_pattern is not None:
        _collect_match_pattern_bound_names(case.tuple_pattern, names)
    if case.class_pattern is not None:
        _collect_match_pattern_bound_names((case.class_pattern,), names)
    return names


def _collect_match_pattern_bound_names(
    patterns: Iterable[MatchPattern], names: set[str]
) -> None:
    for pattern in patterns:
        if pattern.bind_name is not None:
            names.add(pattern.bind_name)
        if pattern.elements:
            _collect_match_pattern_bound_names(pattern.elements, names)
        if pattern.fields:
            _collect_match_pattern_bound_names(
                (field_pattern for _, field_pattern in pattern.fields),
                names,
            )


def _targets_in_expression(
    expr: Expr,
    captures: frozenset[str],
    lookup_binding: Callable[[str], _CaptureBinding | None],
    *,
    bound: set[str],
    globals_: set[str],
) -> frozenset[str]:
    if isinstance(expr, RefOf) and isinstance(expr.target, Name):
        name = expr.target.name
        if name in captures and name not in bound and name not in globals_:
            binding = lookup_binding(name)
            if binding is not None and binding.scope == "local":
                return frozenset({name})
    if isinstance(expr, LambdaExpr):
        return _targets_in_statements(
            expr.body,
            captures,
            lookup_binding,
            bound=set(bound) | {param.name for param in expr.params},
            globals_=set(globals_),
        )
    if isinstance(expr, LocalFunctionExpr):
        return _targets_in_statements(
            expr.body,
            captures,
            lookup_binding,
            bound=set(bound) | {expr.name, *(param.name for param in expr.params)},
            globals_=set(globals_),
        )
    return frozenset(
        target
        for child in _expression_children(expr)
        for target in _targets_in_expression(
            child,
            captures,
            lookup_binding,
            bound=bound,
            globals_=globals_,
        )
    )


def _expression_children(expr: Expr) -> tuple[Expr, ...]:
    if isinstance(expr, (ListLiteral, SetLiteral, TupleLiteral, ArrayLiteral)):
        return expr.elements
    if isinstance(expr, DictLiteral):
        return tuple(part for entry in expr.entries for part in entry)
    if isinstance(expr, (IsInstance, TypeOf, TypeIs, HasAttr)):
        return (expr.expr,)
    if isinstance(expr, (VariantCons, UnsafeCast, StarArg, KwStarArg)):
        return (expr.value,)
    if isinstance(expr, BinOp):
        return (expr.left, expr.right)
    if isinstance(expr, UnaryOp):
        return (expr.operand,)
    if isinstance(expr, ConditionalExpr):
        return (expr.condition, expr.true_expr, expr.false_expr)
    if isinstance(expr, Call):
        return (
            *expr.args,
            *(value for _, value in expr.kwargs),
            *(kwstar_value(item) for item in expr.kwarg_unpacks),
        )
    if isinstance(expr, Invoke):
        return (
            expr.callable_expr,
            *expr.args,
            *(value for _, value in expr.kwargs),
            *(kwstar_value(item) for item in expr.kwarg_unpacks),
        )
    if isinstance(expr, NewObject):
        return (
            *expr.args,
            *(value for _, value in expr.kwargs),
            *(kwstar_value(item) for item in expr.kwarg_unpacks),
        )
    if isinstance(expr, FieldAccess):
        return (expr.receiver,)
    if isinstance(expr, MethodCall):
        return (
            expr.receiver,
            *expr.args,
            *(value for _, value in expr.kwargs),
            *(kwstar_value(item) for item in expr.kwarg_unpacks),
        )
    if isinstance(expr, IndexAccess):
        return (expr.receiver, expr.index)
    if isinstance(expr, SliceExpr):
        return tuple(
            part for part in (expr.start, expr.stop, expr.step) if part is not None
        )
    if isinstance(expr, RefOf):
        return (expr.target,)
    if isinstance(expr, Deref):
        return (expr.ref,)
    if isinstance(expr, TuplePatternMatch):
        return (expr.subject, *_match_pattern_expression_children(expr.elements))
    if isinstance(expr, ClassPatternMatch):
        return (expr.subject, *_match_pattern_expression_children((expr.pattern,)))
    if isinstance(expr, LiteralPatternMatch):
        return (expr.subject, expr.literal)
    return ()


def _match_pattern_expression_children(
    patterns: Iterable[MatchPattern],
) -> tuple[Expr, ...]:
    children: list[Expr] = []
    for pattern in patterns:
        if pattern.literal is not None:
            children.append(pattern.literal)
        if pattern.elements:
            children.extend(_match_pattern_expression_children(pattern.elements))
        if pattern.fields:
            children.extend(
                _match_pattern_expression_children(
                    field_pattern for _, field_pattern in pattern.fields
                )
            )
    return tuple(children)


def kwstar_value(expr: Expr) -> Expr:
    """Provide TypeFlow's kwstar_value operation."""
    if isinstance(expr, KwStarArg):
        return expr.value
    return expr
