"""CFG construction for the independent TypeFlow IR."""
from __future__ import annotations

from collections.abc import Callable as TypingCallable
from collections.abc import Iterable
from dataclasses import dataclass, field

from typeflow.model import (
    Assign,
    BinOp,
    Break,
    Call,
    ClassPatternMatch,
    Continue,
    Del,
    Escape,
    ExceptHandler,
    ExceptionBind,
    Expr,
    ExprStmt,
    FieldAssign,
    For,
    ForIterableNonEmpty,
    ForIterBinding,
    GlobalDecl,
    If,
    IndexAssign,
    IsInstance,
    Literal,
    LiteralPatternMatch,
    Match,
    MatchBind,
    MatchCase,
    MatchNonExhaustive,
    MatchPattern,
    MatchUnbind,
    Name,
    NonlocalDecl,
    Pass,
    Raise,
    RefAssign,
    Return,
    Stmt,
    Try,
    TupleAssign,
    TuplePatternMatch,
    VarDecl,
    While,
)

BlockId = int
@dataclass(frozen=True)
class Edge:
    source: BlockId
    target: BlockId
    condition: Expr | None = None
    truthy: bool | None = None
    exception_value: Expr | None = None
    exception_handler_type: str | None = None
    exception_bind_name: str | None = None
    exception_bind_annotation: str | None = None
    exception_prior_handlers: tuple[str | None, ...] = ()
    exception_unhandled_handlers: tuple[str | None, ...] | None = None
    stop_iteration_expr: Expr | Stmt | None = None
    stop_iteration_condition: bool = False
@dataclass(frozen=True)
class ExceptionRoute:
    handler_indices: tuple[int, ...]
    may_unhandled: bool = False
@dataclass(frozen=True)
class ControlFinally:
    body: tuple[Stmt, ...]
    loop_depth: int
@dataclass
class BasicBlock:
    id: BlockId
    statements: list[Stmt] = field(default_factory=list)
    returns: bool = False
    raises: bool = False
    jumps: bool = False
    return_value: Expr | None = None
    return_stmt: Return | None = None
    raise_value: Expr | None = None

    @property
    def terminated(self) -> bool:
        return self.returns or self.raises or self.jumps
@dataclass
class ControlFlowGraph:
    entry: BlockId
    exit: BlockId
    blocks: dict[BlockId, BasicBlock]
    edges: tuple[Edge, ...]

    def successors(self, block_id: BlockId) -> tuple[Edge, ...]:
        return tuple(edge for edge in self.edges if edge.source == block_id)

    def predecessors(self, block_id: BlockId) -> tuple[Edge, ...]:
        return tuple(edge for edge in self.edges if edge.target == block_id)

def _conservative_exception_route(value: Expr | None, handlers: tuple[ExceptHandler, ...]) -> ExceptionRoute:
    del value
    candidates: list[int] = []
    for index, handler in enumerate(handlers):
        candidates.append(index)
        if handler.type_name is None:
            return ExceptionRoute(tuple(candidates), may_unhandled=False)
    return ExceptionRoute(tuple(candidates), may_unhandled=True)

def _is_stop_iteration_raise(stmt: Raise) -> bool:
    if isinstance(stmt.value, Name):
        return stmt.value.name == "StopIteration"
    if isinstance(stmt.value, Call):
        return stmt.value.name == "StopIteration" and not stmt.value.args and not stmt.value.kwargs and not stmt.value.kwarg_unpacks
    return False

from ._cfg_builder_part_01 import _CFGBuilderPart01
from ._cfg_builder_part_02 import _CFGBuilderPart02
from ._cfg_builder_part_03 import _CFGBuilderPart03


class CFGBuilder(
    _CFGBuilderPart01,
    _CFGBuilderPart02,
    _CFGBuilderPart03,
):
    """通过有界职责分片组合原有 CFGBuilder 行为。"""
