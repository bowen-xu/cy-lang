"""HIR 声明节点消费的中性作用域只读契约。"""

from __future__ import annotations

from typing import Protocol

__all__: list[str] = ["OverloadSetView", "ScopeOverloadView"]


class OverloadSetView[FunctionT](Protocol):
    """声明作用域 overload 集合的最小只读表面。"""

    funcs: list[FunctionT]


class ScopeOverloadView[FunctionT](Protocol):
    """声明 HIR 节点引用作用域所需的 overload 表面。"""

    overloads: dict[str, OverloadSetView[FunctionT]]
