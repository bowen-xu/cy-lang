"""Protocol for adapting compiler HIR into TypeFlow statements.

This module intentionally does not import `cyc`.  The Cy compiler can provide
a concrete subclass later, while the TypeFlow core remains independently
testable.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from typeflow.model import Expr, Stmt

__all__: list[str] = ["HIRAdapter", "UnsupportedHIRNode"]


class UnsupportedHIRNode(TypeError):
    """表示 TypeFlow 的 UnsupportedHIRNode 领域对象或协作职责。"""



@runtime_checkable
class HIRAdapter(Protocol):
    """表示 TypeFlow 的 HIRAdapter 领域对象或协作职责。"""

    def adapt_stmt(self, node: object) -> Stmt:
        """提供 TypeFlow 的 adapt_stmt 操作。"""
        raise UnsupportedHIRNode(node)

    def adapt_expr(self, node: object) -> Expr:
        """提供 TypeFlow 的 adapt_expr 操作。"""
        raise UnsupportedHIRNode(node)

    def adapt_module_body(self, nodes: object) -> list[Stmt]:
        """提供 TypeFlow 的 adapt_module_body 操作。"""
        raise UnsupportedHIRNode(nodes)
