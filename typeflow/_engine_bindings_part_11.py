"""EngineBindings 职责的第 11 个有界实现分片。"""

from __future__ import annotations

__all__: list[str] = []

from typeflow._engine_helpers import (
    _kwstar_value,
    _target_names,
)
from typeflow._engine_model import (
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
    Iterable,
    KwStarArg,
    LambdaExpr,
    ListLiteral,
    LiteralPatternMatch,
    LocalFunctionExpr,
    Match,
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
    TypeEnv,
    TypeIs,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VarDecl,
    VariantCons,
    While,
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

    def _free_names_in_stmts(
        self,
        stmts: tuple[Stmt, ...] | list[Stmt],
        *,
        bound: set[str],
        globals_: set[str],
    ) -> set[str]:
        free: set[str] = set()
        current_bound = set(bound)
        current_globals = set(globals_)
        for stmt in stmts:
            if isinstance(stmt, GlobalDecl):
                current_globals.update(stmt.names)
                continue
            if isinstance(stmt, NonlocalDecl):
                free.update(stmt.names)
                continue
            free.update(self._free_names_in_stmt(stmt, bound=current_bound, globals_=current_globals))
            current_bound.update(self._stmt_bound_names(stmt))
        return free - current_bound - current_globals

    def _free_names_in_stmt(self, stmt: Stmt, *, bound: set[str], globals_: set[str]) -> set[str]:
        free: set[str] = set()
        if isinstance(stmt, VarDecl):
            if stmt.initializer is not None:
                free.update(self._free_names_in_expr(stmt.initializer, bound=bound, globals_=globals_))
        elif isinstance(stmt, Assign):
            free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
            if stmt.name not in bound and stmt.name not in globals_:
                free.add(stmt.name)
        elif isinstance(stmt, TupleAssign):
            free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
            for target in stmt.targets:
                free.update(self._free_names_in_assignment_target(target, bound=bound, globals_=globals_))
        elif isinstance(stmt, FieldAssign):
            free.update(self._free_names_in_expr(stmt.receiver, bound=bound, globals_=globals_))
            free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
        elif isinstance(stmt, IndexAssign):
            free.update(self._free_names_in_expr(stmt.receiver, bound=bound, globals_=globals_))
            free.update(self._free_names_in_expr(stmt.index, bound=bound, globals_=globals_))
            free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
        elif isinstance(stmt, RefAssign):
            free.update(self._free_names_in_expr(stmt.ref, bound=bound, globals_=globals_))
            free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
        elif isinstance(stmt, Del):
            free.update(self._free_names_in_expr(stmt.target, bound=bound, globals_=globals_))
        elif isinstance(stmt, Escape):
            free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
        elif isinstance(stmt, ExprStmt):
            free.update(self._free_names_in_expr(stmt.expr, bound=bound, globals_=globals_))
        elif isinstance(stmt, If):
            free.update(self._free_names_in_expr(stmt.condition, bound=bound, globals_=globals_))
            free.update(self._free_names_in_stmts(stmt.then_body, bound=set(bound), globals_=set(globals_)))
            free.update(self._free_names_in_stmts(stmt.else_body, bound=set(bound), globals_=set(globals_)))
        elif isinstance(stmt, While):
            free.update(self._free_names_in_expr(stmt.condition, bound=bound, globals_=globals_))
            free.update(self._free_names_in_stmts(stmt.body, bound=set(bound), globals_=set(globals_)))
        elif isinstance(stmt, For):
            free.update(self._free_names_in_expr(stmt.iterable, bound=bound, globals_=globals_))
            free.update(self._free_names_in_for_target(stmt.target, bound=bound, globals_=globals_))
            loop_bound = set(bound) | set(_target_names(stmt.target))
            free.update(self._free_names_in_stmts(stmt.body, bound=loop_bound, globals_=set(globals_)))
        elif isinstance(stmt, Raise):
            if stmt.value is not None:
                free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
        elif isinstance(stmt, Try):
            free.update(self._free_names_in_stmts(stmt.try_body, bound=set(bound), globals_=set(globals_)))
            for handler in stmt.handlers:
                handler_bound = set(bound)
                if handler.name is not None:
                    handler_bound.add(handler.name)
                free.update(self._free_names_in_stmts(handler.body, bound=handler_bound, globals_=set(globals_)))
            free.update(self._free_names_in_stmts(stmt.finally_body, bound=set(bound), globals_=set(globals_)))
        elif isinstance(stmt, Match):
            free.update(self._free_names_in_expr(stmt.subject, bound=bound, globals_=globals_))
            for case in stmt.cases:
                case_bound = set(bound)
                if case.bind_name is not None:
                    case_bound.add(case.bind_name)
                if case.literal is not None:
                    free.update(self._free_names_in_expr(case.literal, bound=bound, globals_=globals_))
                if case.tuple_pattern is not None:
                    free.update(self._free_names_in_match_patterns(case.tuple_pattern, bound=bound, globals_=globals_))
                if case.class_pattern is not None:
                    free.update(self._free_names_in_match_patterns((case.class_pattern,), bound=bound, globals_=globals_))
                if case.guard is not None:
                    free.update(self._free_names_in_expr(case.guard, bound=case_bound, globals_=globals_))
                free.update(self._free_names_in_stmts(case.body, bound=case_bound, globals_=set(globals_)))
        elif isinstance(stmt, Return):
            if stmt.value is not None:
                free.update(self._free_names_in_expr(stmt.value, bound=bound, globals_=globals_))
        return free - bound - globals_

    def _stmt_bound_names(self, stmt: Stmt) -> set[str]:
        if isinstance(stmt, VarDecl):
            return {stmt.name}
        if isinstance(stmt, TupleAssign):
            return set().union(*(_target_names(target) for target in stmt.targets))
        if isinstance(stmt, For):
            return set(_target_names(stmt.target))
        return set()

    def _free_names_in_assignment_target(self, target: AssignmentTarget, *, bound: set[str], globals_: set[str]) -> set[str]:
        if isinstance(target, str):
            return {target} if target not in bound and target not in globals_ else set()
        if isinstance(target, Name):
            return {target.name} if target.name not in bound and target.name not in globals_ else set()
        if isinstance(target, FieldAccess):
            return self._free_names_in_expr(target.receiver, bound=bound, globals_=globals_)
        if isinstance(target, IndexAccess):
            return (
                self._free_names_in_expr(target.receiver, bound=bound, globals_=globals_)
                | self._free_names_in_expr(target.index, bound=bound, globals_=globals_)
            )
        if isinstance(target, Deref):
            return self._free_names_in_expr(target.ref, bound=bound, globals_=globals_)
        if isinstance(target, tuple):
            return set().union(
                *(self._free_names_in_assignment_target(item, bound=bound, globals_=globals_) for item in target)
            )
        if isinstance(target, (TupleLiteral, ListLiteral)):
            return set().union(
                *(self._free_names_in_assignment_target(item, bound=bound, globals_=globals_) for item in target.elements)
            )
        return self._free_names_in_expr(target, bound=bound, globals_=globals_)

    def _free_names_in_for_target(self, target: AssignmentTarget, *, bound: set[str], globals_: set[str]) -> set[str]:
        if isinstance(target, (str, Name)):
            return set()
        if isinstance(target, FieldAccess):
            return self._free_names_in_expr(target.receiver, bound=bound, globals_=globals_)
        if isinstance(target, IndexAccess):
            return (
                self._free_names_in_expr(target.receiver, bound=bound, globals_=globals_)
                | self._free_names_in_expr(target.index, bound=bound, globals_=globals_)
            )
        if isinstance(target, Deref):
            return self._free_names_in_expr(target.ref, bound=bound, globals_=globals_)
        if isinstance(target, tuple):
            return set().union(*(self._free_names_in_for_target(item, bound=bound, globals_=globals_) for item in target))
        if isinstance(target, (TupleLiteral, ListLiteral)):
            return set().union(*(self._free_names_in_for_target(item, bound=bound, globals_=globals_) for item in target.elements))
        return self._free_names_in_expr(target, bound=bound, globals_=globals_)
