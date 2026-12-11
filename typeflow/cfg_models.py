"""TypeFlow CFG data models and exception routing rules."""

from __future__ import annotations

from dataclasses import dataclass, field

from typeflow.model import Call, ExceptHandler, Expr, Name, Raise, Return, Stmt

__all__: list[str] = [
    "BasicBlock",
    "BlockId",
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
    """Represent a conditional, exception, or loop control-flow edge."""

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
    """Describe candidate exception handlers and potential unhandled paths."""

    handler_indices: tuple[int, ...]
    may_unhandled: bool = False


@dataclass(frozen=True)
class ControlFinally:
    """Store a finally body and its enclosing loop depth."""

    body: tuple[Stmt, ...]
    loop_depth: int


@dataclass
class BasicBlock:
    """Store the statements and termination facts of a basic block."""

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
        """Determine whether a basic block cannot continue normal control flow."""

        return self.returns or self.raises or self.jumps


@dataclass
class ControlFlowGraph:
    """Store the entry, exit, block data, and directed edges of a CFG."""

    entry: BlockId
    exit: BlockId
    blocks: dict[BlockId, BasicBlock]
    edges: tuple[Edge, ...]

    def successors(self, block_id: BlockId) -> tuple[Edge, ...]:
        """Return outgoing edges of the specified block."""

        return tuple(edge for edge in self.edges if edge.source == block_id)

    def predecessors(self, block_id: BlockId) -> tuple[Edge, ...]:
        """Return incoming edges of the specified block."""

        return tuple(edge for edge in self.edges if edge.target == block_id)


def conservative_exception_route(
    value: Expr | None, handlers: tuple[ExceptHandler, ...]
) -> ExceptionRoute:
    """Generate conservative routing for exception values that cannot be statically narrowed."""

    del value
    candidates: list[int] = []
    for index, handler in enumerate(handlers):
        candidates.append(index)
        if handler.type_name is None:
            return ExceptionRoute(tuple(candidates), may_unhandled=False)
    return ExceptionRoute(tuple(candidates), may_unhandled=True)


def is_stop_iteration_raise(stmt: Raise) -> bool:
    """Check whether a raise statement explicitly raises StopIteration."""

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
