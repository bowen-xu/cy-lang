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
    pass


@runtime_checkable
class HIRAdapter(Protocol):
    def adapt_stmt(self, node: object) -> Stmt:
        raise UnsupportedHIRNode(node)

    def adapt_expr(self, node: object) -> Expr:
        raise UnsupportedHIRNode(node)

    def adapt_module_body(self, nodes: object) -> list[Stmt]:
        raise UnsupportedHIRNode(nodes)
