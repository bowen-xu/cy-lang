"""EngineBindings 职责的第 10 个有界实现分片。"""

from __future__ import annotations

__all__: list[str] = []

from typeflow._engine_helpers import (
    _target_names,
)
from typeflow._engine_model import (
    Assign,
    Del,
    Escape,
    ExprStmt,
    FieldAssign,
    For,
    If,
    IndexAssign,
    Match,
    Raise,
    RefAssign,
    Return,
    Stmt,
    Try,
    TupleAssign,
    TypeEnv,
    VarDecl,
    While,
)


class _EngineBindingsPart10:
    """保持原 TypeFlowEngine 私有方法契约的内聚分片。"""

    def _local_ref_targets_created_from_capture_stmt(
        self,
        stmt: Stmt,
        captures: frozenset[str],
        env: TypeEnv,
        *,
        bound: set[str],
        globals_: set[str],
    ) -> frozenset[str]:
        targets: set[str] = set()
        if isinstance(stmt, VarDecl):
            if stmt.initializer is not None:
                targets.update(
                    self._local_ref_targets_created_from_capture_expr(
                        stmt.initializer,
                        captures,
                        env,
                        bound=bound,
                        globals_=globals_,
                    )
                )
        elif isinstance(stmt, Assign):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.value,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, TupleAssign):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.value,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, FieldAssign):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.receiver,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.value,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, IndexAssign):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.receiver,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.index,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.value,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, RefAssign):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.ref,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.value,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, Del):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.target,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, Escape):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.value,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, ExprStmt):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.expr,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
        elif isinstance(stmt, If):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.condition,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            targets.update(
                self._local_ref_targets_created_from_captures(
                    stmt.then_body,
                    captures,
                    env,
                    bound=set(bound),
                    globals_=set(globals_),
                )
            )
            targets.update(
                self._local_ref_targets_created_from_captures(
                    stmt.else_body,
                    captures,
                    env,
                    bound=set(bound),
                    globals_=set(globals_),
                )
            )
        elif isinstance(stmt, While):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.condition,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            targets.update(
                self._local_ref_targets_created_from_captures(
                    stmt.body,
                    captures,
                    env,
                    bound=set(bound),
                    globals_=set(globals_),
                )
            )
        elif isinstance(stmt, For):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.iterable,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            loop_bound = set(bound) | set(_target_names(stmt.target))
            targets.update(
                self._local_ref_targets_created_from_captures(
                    stmt.body,
                    captures,
                    env,
                    bound=loop_bound,
                    globals_=set(globals_),
                )
            )
        elif isinstance(stmt, Raise):
            if stmt.value is not None:
                targets.update(
                    self._local_ref_targets_created_from_capture_expr(
                        stmt.value,
                        captures,
                        env,
                        bound=bound,
                        globals_=globals_,
                    )
                )
        elif isinstance(stmt, Try):
            targets.update(
                self._local_ref_targets_created_from_captures(
                    stmt.try_body,
                    captures,
                    env,
                    bound=set(bound),
                    globals_=set(globals_),
                )
            )
            for handler in stmt.handlers:
                handler_bound = set(bound)
                if handler.name is not None:
                    handler_bound.add(handler.name)
                targets.update(
                    self._local_ref_targets_created_from_captures(
                        handler.body,
                        captures,
                        env,
                        bound=handler_bound,
                        globals_=set(globals_),
                    )
                )
            targets.update(
                self._local_ref_targets_created_from_captures(
                    stmt.finally_body,
                    captures,
                    env,
                    bound=set(bound),
                    globals_=set(globals_),
                )
            )
        elif isinstance(stmt, Match):
            targets.update(
                self._local_ref_targets_created_from_capture_expr(
                    stmt.subject,
                    captures,
                    env,
                    bound=bound,
                    globals_=globals_,
                )
            )
            for case in stmt.cases:
                case_bound = set(bound)
                if case.bind_name is not None:
                    case_bound.add(case.bind_name)
                if case.guard is not None:
                    targets.update(
                        self._local_ref_targets_created_from_capture_expr(
                            case.guard,
                            captures,
                            env,
                            bound=case_bound,
                            globals_=globals_,
                        )
                    )
                targets.update(
                    self._local_ref_targets_created_from_captures(
                        case.body,
                        captures,
                        env,
                        bound=case_bound,
                        globals_=set(globals_),
                    )
                )
        elif isinstance(stmt, Return):
            if stmt.value is not None:
                targets.update(
                    self._local_ref_targets_created_from_capture_expr(
                        stmt.value,
                        captures,
                        env,
                        bound=bound,
                        globals_=globals_,
                    )
                )
        return frozenset(targets)
