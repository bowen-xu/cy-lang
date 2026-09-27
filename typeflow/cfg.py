"""CFG construction for the independent TypeFlow IR."""

from __future__ import annotations

from dataclasses import dataclass, field

from typeflow.model import (
    Call,
    ExceptHandler,
    Expr,
    Name,
    Raise,
    Return,
    Stmt,
)

__all__: list[str] = [
    "BasicBlock",
    "BlockId",
    "CFGBuilder",
    "ControlFinally",
    "ControlFlowGraph",
    "Edge",
    "ExceptionRoute",
    "conservative_exception_route",
    "is_stop_iteration_raise",
]

BlockId = int


@dataclass(frozen=True)
class Edge:
    """Represent one conditional, exceptional, or loop CFG transition."""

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
    """Describe candidate exception handlers and possible unhandled flow."""

    handler_indices: tuple[int, ...]
    may_unhandled: bool = False


@dataclass(frozen=True)
class ControlFinally:
    """Store a finally body and its enclosing loop depth."""

    body: tuple[Stmt, ...]
    loop_depth: int


@dataclass
class BasicBlock:
    """Store statements and termination facts for one basic block."""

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
        """Return whether the block cannot continue through normal flow."""

        return self.returns or self.raises or self.jumps


@dataclass
class ControlFlowGraph:
    """Store CFG entry/exit blocks, block data, and directed edges."""

    entry: BlockId
    exit: BlockId
    blocks: dict[BlockId, BasicBlock]
    edges: tuple[Edge, ...]

    def successors(self, block_id: BlockId) -> tuple[Edge, ...]:
        """Return outgoing edges for a block."""

        return tuple(edge for edge in self.edges if edge.source == block_id)

    def predecessors(self, block_id: BlockId) -> tuple[Edge, ...]:
        """Return incoming edges for a block."""

        return tuple(edge for edge in self.edges if edge.target == block_id)


def conservative_exception_route(
    value: Expr | None, handlers: tuple[ExceptHandler, ...]
) -> ExceptionRoute:
    """为无法静态收窄的异常值生成保守路由。"""

    del value
    candidates: list[int] = []
    for index, handler in enumerate(handlers):
        candidates.append(index)
        if handler.type_name is None:
            return ExceptionRoute(tuple(candidates), may_unhandled=False)
    return ExceptionRoute(tuple(candidates), may_unhandled=True)


def is_stop_iteration_raise(stmt: Raise) -> bool:
    """判断 raise 语句是否显式抛出 StopIteration。"""

    if isinstance(stmt.value, Name):
        return stmt.value.name == "StopIteration"
    if isinstance(stmt.value, Call):
        return (
            stmt.value.name == "StopIteration"
            and not stmt.value.args
            and not stmt.value.kwargs
            and not stmt.value.kwarg_unpacks
        )
    return False


from .cfg_builder_part_01 import CFGBuilderPart01
from .cfg_builder_part_02 import CFGBuilderPart02
from .cfg_builder_part_03 import CFGBuilderPart03


class CFGBuilder(
    CFGBuilderPart01,
    CFGBuilderPart02,
    CFGBuilderPart03,
):
    """通过有界职责分片组合原有 CFGBuilder 行为。"""
