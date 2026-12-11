"""Free-name analysis for TypeFlow closure capture."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from typeflow.model import (
    ArrayLiteral,
    Assign,
    AssignmentTarget,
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
    Move,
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

__all__: list[str] = ["bound_names_after_statement", "free_names_in_statements"]


def free_names_in_statements(
    statements: Sequence[Stmt],
    *,
    bound: Iterable[str] = (),
    globals_: Iterable[str] = (),
) -> frozenset[str]:
    """Return names referenced by the statement sequence but not bound within the current closure.

    Args:
        statements: TypeFlow statements to analyze.
        bound: Names already bound in the closure before entering the statement sequence.
        globals_: Names explicitly declared as module globals.

    Returns:
        Set of names that the closure must capture from enclosing scopes.
    """

    return frozenset(
        _free_names_in_statements(
            statements,
            bound=set(bound),
            globals_=set(globals_),
        )
    )


def bound_names_after_statement(statement: Stmt) -> frozenset[str]:
    """Return names newly bound in the current lexical scope after executing the statement."""

    return frozenset(_statement_bound_names(statement))


def _free_names_in_statements(
    statements: Sequence[Stmt],
    *,
    bound: set[str],
    globals_: set[str],
) -> set[str]:
    free: set[str] = set()
    current_bound = set(bound)
    current_globals = set(globals_)
    for statement in statements:
        if isinstance(statement, GlobalDecl):
            current_globals.update(statement.names)
            continue
        if isinstance(statement, NonlocalDecl):
            free.update(statement.names)
            continue
        free.update(
            _free_names_in_statement(
                statement,
                bound=current_bound,
                globals_=current_globals,
            )
        )
        current_bound.update(_statement_bound_names(statement))
    return free - current_bound - current_globals


def _free_names_in_statement(
    statement: Stmt,
    *,
    bound: set[str],
    globals_: set[str],
) -> set[str]:
    free: set[str] = set()
    if isinstance(statement, VarDecl):
        if statement.initializer is not None:
            free.update(
                _free_names_in_expression(
                    statement.initializer, bound=bound, globals_=globals_
                )
            )
    elif isinstance(statement, Assign):
        free.update(
            _free_names_in_expression(statement.value, bound=bound, globals_=globals_)
        )
        if statement.name not in bound and statement.name not in globals_:
            free.add(statement.name)
    elif isinstance(statement, TupleAssign):
        free.update(
            _free_names_in_expression(statement.value, bound=bound, globals_=globals_)
        )
        for target in statement.targets:
            free.update(
                _free_names_in_assignment_target(target, bound=bound, globals_=globals_)
            )
    elif isinstance(statement, FieldAssign):
        free.update(
            _free_names_in_expression(
                statement.receiver, bound=bound, globals_=globals_
            )
        )
        free.update(
            _free_names_in_expression(statement.value, bound=bound, globals_=globals_)
        )
    elif isinstance(statement, IndexAssign):
        free.update(
            _free_names_in_expression(
                statement.receiver, bound=bound, globals_=globals_
            )
        )
        free.update(
            _free_names_in_expression(statement.index, bound=bound, globals_=globals_)
        )
        free.update(
            _free_names_in_expression(statement.value, bound=bound, globals_=globals_)
        )
    elif isinstance(statement, RefAssign):
        free.update(
            _free_names_in_expression(statement.ref, bound=bound, globals_=globals_)
        )
        free.update(
            _free_names_in_expression(statement.value, bound=bound, globals_=globals_)
        )
    elif isinstance(statement, Del):
        free.update(
            _free_names_in_expression(statement.target, bound=bound, globals_=globals_)
        )
    elif isinstance(statement, Escape):
        free.update(
            _free_names_in_expression(statement.value, bound=bound, globals_=globals_)
        )
    elif isinstance(statement, ExprStmt):
        free.update(
            _free_names_in_expression(statement.expr, bound=bound, globals_=globals_)
        )
    elif isinstance(statement, If):
        free.update(
            _free_names_in_expression(
                statement.condition, bound=bound, globals_=globals_
            )
        )
        free.update(
            _free_names_in_statements(
                statement.then_body, bound=set(bound), globals_=set(globals_)
            )
        )
        free.update(
            _free_names_in_statements(
                statement.else_body, bound=set(bound), globals_=set(globals_)
            )
        )
    elif isinstance(statement, While):
        free.update(
            _free_names_in_expression(
                statement.condition, bound=bound, globals_=globals_
            )
        )
        free.update(
            _free_names_in_statements(
                statement.body, bound=set(bound), globals_=set(globals_)
            )
        )
    elif isinstance(statement, For):
        free.update(
            _free_names_in_expression(
                statement.iterable, bound=bound, globals_=globals_
            )
        )
        free.update(
            _free_names_in_for_target(statement.target, bound=bound, globals_=globals_)
        )
        loop_bound = set(bound) | set(_target_names(statement.target))
        free.update(
            _free_names_in_statements(
                statement.body, bound=loop_bound, globals_=set(globals_)
            )
        )
    elif isinstance(statement, Raise):
        if statement.value is not None:
            free.update(
                _free_names_in_expression(
                    statement.value, bound=bound, globals_=globals_
                )
            )
    elif isinstance(statement, Try):
        free.update(
            _free_names_in_statements(
                statement.try_body, bound=set(bound), globals_=set(globals_)
            )
        )
        for handler in statement.handlers:
            handler_bound = set(bound)
            if handler.name is not None:
                handler_bound.add(handler.name)
            free.update(
                _free_names_in_statements(
                    handler.body, bound=handler_bound, globals_=set(globals_)
                )
            )
        free.update(
            _free_names_in_statements(
                statement.finally_body, bound=set(bound), globals_=set(globals_)
            )
        )
    elif isinstance(statement, Match):
        free.update(
            _free_names_in_expression(statement.subject, bound=bound, globals_=globals_)
        )
        for case in statement.cases:
            case_bound = set(bound) | _match_case_bound_names(case)
            if case.literal is not None:
                free.update(
                    _free_names_in_expression(
                        case.literal, bound=bound, globals_=globals_
                    )
                )
            if case.tuple_pattern is not None:
                free.update(
                    _free_names_in_match_patterns(
                        case.tuple_pattern, bound=bound, globals_=globals_
                    )
                )
            if case.class_pattern is not None:
                free.update(
                    _free_names_in_match_patterns(
                        (case.class_pattern,), bound=bound, globals_=globals_
                    )
                )
            if case.guard is not None:
                free.update(
                    _free_names_in_expression(
                        case.guard, bound=case_bound, globals_=globals_
                    )
                )
            free.update(
                _free_names_in_statements(
                    case.body, bound=case_bound, globals_=set(globals_)
                )
            )
    elif isinstance(statement, Return) and statement.value is not None:
        free.update(
            _free_names_in_expression(statement.value, bound=bound, globals_=globals_)
        )
    return free - bound - globals_


def _statement_bound_names(statement: Stmt) -> set[str]:
    if isinstance(statement, VarDecl):
        return {statement.name}
    if isinstance(statement, TupleAssign):
        return _merge_name_groups(_target_names(target) for target in statement.targets)
    if isinstance(statement, For):
        return set(_target_names(statement.target))
    if isinstance(statement, Match):
        return _merge_name_groups(
            _match_case_bound_names(case) for case in statement.cases
        )
    return set()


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


def _free_names_in_assignment_target(
    target: AssignmentTarget,
    *,
    bound: set[str],
    globals_: set[str],
) -> set[str]:
    if isinstance(target, str):
        return {target} if target not in bound and target not in globals_ else set()
    if isinstance(target, Name):
        return (
            {target.name}
            if target.name not in bound and target.name not in globals_
            else set()
        )
    if isinstance(target, FieldAccess):
        return _free_names_in_expression(
            target.receiver, bound=bound, globals_=globals_
        )
    if isinstance(target, IndexAccess):
        return _free_names_in_expression(
            target.receiver,
            bound=bound,
            globals_=globals_,
        ) | _free_names_in_expression(target.index, bound=bound, globals_=globals_)
    if isinstance(target, Deref):
        return _free_names_in_expression(target.ref, bound=bound, globals_=globals_)
    if isinstance(target, tuple):
        return _merge_name_groups(
            _free_names_in_assignment_target(item, bound=bound, globals_=globals_)
            for item in target
        )
    if isinstance(target, (TupleLiteral, ListLiteral)):
        return _merge_name_groups(
            _free_names_in_assignment_target(item, bound=bound, globals_=globals_)
            for item in target.elements
        )
    return _free_names_in_expression(target, bound=bound, globals_=globals_)


def _free_names_in_for_target(
    target: AssignmentTarget,
    *,
    bound: set[str],
    globals_: set[str],
) -> set[str]:
    if isinstance(target, (str, Name)):
        return set()
    if isinstance(target, FieldAccess):
        return _free_names_in_expression(
            target.receiver, bound=bound, globals_=globals_
        )
    if isinstance(target, IndexAccess):
        return _free_names_in_expression(
            target.receiver,
            bound=bound,
            globals_=globals_,
        ) | _free_names_in_expression(target.index, bound=bound, globals_=globals_)
    if isinstance(target, Deref):
        return _free_names_in_expression(target.ref, bound=bound, globals_=globals_)
    if isinstance(target, tuple):
        return _merge_name_groups(
            _free_names_in_for_target(item, bound=bound, globals_=globals_)
            for item in target
        )
    if isinstance(target, (TupleLiteral, ListLiteral)):
        return _merge_name_groups(
            _free_names_in_for_target(item, bound=bound, globals_=globals_)
            for item in target.elements
        )
    return _free_names_in_expression(target, bound=bound, globals_=globals_)


def _free_names_in_expression(
    expr: Expr, *, bound: set[str], globals_: set[str]
) -> set[str]:
    if isinstance(expr, Name):
        return (
            {expr.name}
            if expr.name not in bound and expr.name not in globals_
            else set()
        )
    if isinstance(expr, Move):
        return _free_names_in_expression(expr.target, bound=bound, globals_=globals_)
    if isinstance(expr, LambdaExpr):
        nested_bound = set(bound) | {param.name for param in expr.params}
        return _free_names_in_statements(
            expr.body, bound=nested_bound, globals_=set(globals_)
        )
    if isinstance(expr, LocalFunctionExpr):
        nested_bound = set(bound) | {expr.name} | {param.name for param in expr.params}
        return _free_names_in_statements(
            expr.body, bound=nested_bound, globals_=set(globals_)
        )
    if isinstance(expr, (ListLiteral, SetLiteral, TupleLiteral, ArrayLiteral)):
        return _merge_name_groups(
            _free_names_in_expression(item, bound=bound, globals_=globals_)
            for item in expr.elements
        )
    if isinstance(expr, DictLiteral):
        return _merge_name_groups(
            (
                _free_names_in_expression(key, bound=bound, globals_=globals_)
                | _free_names_in_expression(value, bound=bound, globals_=globals_)
                for key, value in expr.entries
            )
        )
    if isinstance(expr, (IsInstance, TypeOf, TypeIs, HasAttr)):
        return _free_names_in_expression(expr.expr, bound=bound, globals_=globals_)
    if isinstance(expr, (VariantCons, UnsafeCast, StarArg, KwStarArg)):
        return _free_names_in_expression(expr.value, bound=bound, globals_=globals_)
    if isinstance(expr, BinOp):
        return _free_names_in_expression(
            expr.left, bound=bound, globals_=globals_
        ) | _free_names_in_expression(
            expr.right,
            bound=bound,
            globals_=globals_,
        )
    if isinstance(expr, UnaryOp):
        return _free_names_in_expression(expr.operand, bound=bound, globals_=globals_)
    if isinstance(expr, ConditionalExpr):
        return _merge_name_groups(
            _free_names_in_expression(part, bound=bound, globals_=globals_)
            for part in (expr.condition, expr.true_expr, expr.false_expr)
        )
    if isinstance(expr, Call):
        return _free_names_in_call_parts(
            expr.args, expr.kwargs, expr.kwarg_unpacks, bound=bound, globals_=globals_
        )
    if isinstance(expr, Invoke):
        return _free_names_in_expression(
            expr.callable_expr,
            bound=bound,
            globals_=globals_,
        ) | _free_names_in_call_parts(
            expr.args, expr.kwargs, expr.kwarg_unpacks, bound=bound, globals_=globals_
        )
    if isinstance(expr, NewObject):
        return _free_names_in_call_parts(
            expr.args, expr.kwargs, expr.kwarg_unpacks, bound=bound, globals_=globals_
        )
    if isinstance(expr, FieldAccess):
        return _free_names_in_expression(expr.receiver, bound=bound, globals_=globals_)
    if isinstance(expr, MethodCall):
        return _free_names_in_expression(
            expr.receiver,
            bound=bound,
            globals_=globals_,
        ) | _free_names_in_call_parts(
            expr.args, expr.kwargs, expr.kwarg_unpacks, bound=bound, globals_=globals_
        )
    if isinstance(expr, IndexAccess):
        return _free_names_in_expression(
            expr.receiver,
            bound=bound,
            globals_=globals_,
        ) | _free_names_in_expression(expr.index, bound=bound, globals_=globals_)
    if isinstance(expr, SliceExpr):
        return _merge_name_groups(
            _free_names_in_expression(part, bound=bound, globals_=globals_)
            for part in (expr.start, expr.stop, expr.step)
            if part is not None
        )
    if isinstance(expr, RefOf):
        return _free_names_in_expression(expr.target, bound=bound, globals_=globals_)
    if isinstance(expr, Deref):
        return _free_names_in_expression(expr.ref, bound=bound, globals_=globals_)
    if isinstance(expr, TuplePatternMatch):
        return _free_names_in_expression(
            expr.subject,
            bound=bound,
            globals_=globals_,
        ) | _free_names_in_match_patterns(expr.elements, bound=bound, globals_=globals_)
    if isinstance(expr, ClassPatternMatch):
        return _free_names_in_expression(
            expr.subject,
            bound=bound,
            globals_=globals_,
        ) | _free_names_in_match_patterns(
            (expr.pattern,), bound=bound, globals_=globals_
        )
    if isinstance(expr, LiteralPatternMatch):
        return _free_names_in_expression(
            expr.subject,
            bound=bound,
            globals_=globals_,
        ) | _free_names_in_expression(expr.literal, bound=bound, globals_=globals_)
    return set()


def _free_names_in_match_patterns(
    patterns: Iterable[MatchPattern],
    *,
    bound: set[str],
    globals_: set[str],
) -> set[str]:
    free: set[str] = set()
    for pattern in patterns:
        if pattern.kind == "literal" and pattern.literal is not None:
            free.update(
                _free_names_in_expression(
                    pattern.literal, bound=bound, globals_=globals_
                )
            )
        if pattern.elements:
            free.update(
                _free_names_in_match_patterns(
                    pattern.elements, bound=bound, globals_=globals_
                )
            )
        if pattern.fields:
            free.update(
                _free_names_in_match_patterns(
                    (field_pattern for _, field_pattern in pattern.fields),
                    bound=bound,
                    globals_=globals_,
                )
            )
    return free


def _free_names_in_call_parts(
    args: tuple[Expr, ...],
    kwargs: tuple[tuple[str, Expr], ...],
    kwarg_unpacks: tuple[Expr, ...],
    *,
    bound: set[str],
    globals_: set[str],
) -> set[str]:
    free: set[str] = set()
    for arg in args:
        free.update(_free_names_in_expression(arg, bound=bound, globals_=globals_))
    for _, value in kwargs:
        free.update(_free_names_in_expression(value, bound=bound, globals_=globals_))
    for value in kwarg_unpacks:
        free.update(
            _free_names_in_expression(
                kwstar_value(value), bound=bound, globals_=globals_
            )
        )
    return free


def kwstar_value(expr: Expr) -> Expr:
    """Provide the TypeFlow kwstar_value operation."""
    if isinstance(expr, KwStarArg):
        return expr.value
    return expr


def _target_names(target: AssignmentTarget) -> tuple[str, ...]:
    if isinstance(target, str):
        return (target,)
    if isinstance(target, Name):
        return (target.name,)
    if isinstance(target, tuple):
        return tuple(name for item in target for name in _target_names(item))
    if isinstance(target, (TupleLiteral, ListLiteral)):
        return tuple(name for item in target.elements for name in _target_names(item))
    return ()


def _merge_name_groups(groups: Iterable[Iterable[str]]) -> set[str]:
    names: set[str] = set()
    for group in groups:
        names.update(group)
    return names
