"""HIR 声明节点消费的中性作用域只读契约。"""

from __future__ import annotations

from typing import Protocol

__all__: list[str] = ["OverloadSetView", "ScopeOverloadView", "SemanticScopeView"]


class OverloadSetView[FunctionT](Protocol):
    """声明作用域 overload 集合的最小只读表面。"""

    funcs: list[FunctionT]


class ScopeOverloadView[FunctionT](Protocol):
    """声明 HIR 节点引用作用域所需的 overload 表面。"""

    overloads: dict[str, OverloadSetView[FunctionT]]


class SemanticScopeView[NodeT, FunctionT](ScopeOverloadView[FunctionT], Protocol):
    """语义节点执行名称与 overload 查询所需的作用域表面。"""

    parent: SemanticScopeView[NodeT, FunctionT] | None
    symbols: dict[str, NodeT]

    def lookup(self, name: str) -> NodeT | None:
        """沿父作用域查询名称。"""

        ...

    def lookup_local(self, name: str) -> NodeT | None:
        """只查询当前作用域的名称绑定。"""

        ...

    def define(self, name: str, node: NodeT) -> None:
        """在当前作用域绑定名称。"""

        ...

    def add_definition(self, func: FunctionT) -> OverloadSetView[FunctionT]:
        """在当前作用域登记函数 overload。"""

        ...

    def lookup_overloads(self, name: str) -> OverloadSetView[FunctionT] | None:
        """沿作用域链查询 overload 集合。"""

        ...
