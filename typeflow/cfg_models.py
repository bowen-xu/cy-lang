"""TypeFlow CFG 数据模型与异常路由规则。"""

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
    """表示条件、异常或循环控制流边。"""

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
    """描述候选异常处理器及可能的未处理路径。"""

    handler_indices: tuple[int, ...]
    may_unhandled: bool = False


@dataclass(frozen=True)
class ControlFinally:
    """保存 finally 体及其外围循环深度。"""

    body: tuple[Stmt, ...]
    loop_depth: int


@dataclass
class BasicBlock:
    """保存一个基本块的语句和终止事实。"""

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
        """判断基本块是否不能继续普通流。"""

        return self.returns or self.raises or self.jumps


@dataclass
class ControlFlowGraph:
    """保存 CFG 的入口、出口、块数据和有向边。"""

    entry: BlockId
    exit: BlockId
    blocks: dict[BlockId, BasicBlock]
    edges: tuple[Edge, ...]

    def successors(self, block_id: BlockId) -> tuple[Edge, ...]:
        """返回指定块的出边。"""

        return tuple(edge for edge in self.edges if edge.source == block_id)

    def predecessors(self, block_id: BlockId) -> tuple[Edge, ...]:
        """返回指定块的入边。"""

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
