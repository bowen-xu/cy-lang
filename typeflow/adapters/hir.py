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
    """Represent the UnsupportedHIRNode domain object or collaborator responsibility in TypeFlow."""


@runtime_checkable
class HIRAdapter(Protocol):
    """Represent the HIRAdapter domain object or collaborator responsibility in TypeFlow."""

    def adapt_stmt(self, node: object) -> Stmt:
        """Provide the adapt_stmt operation for TypeFlow."""
        raise UnsupportedHIRNode(node)

    def adapt_expr(self, node: object) -> Expr:
        """Provide the adapt_expr operation for TypeFlow."""
        raise UnsupportedHIRNode(node)

    def adapt_module_body(self, nodes: object) -> list[Stmt]:
        """Provide the adapt_module_body operation for TypeFlow."""
        raise UnsupportedHIRNode(nodes)
