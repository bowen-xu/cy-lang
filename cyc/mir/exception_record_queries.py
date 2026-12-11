"""Provide pure HIR queries shared by exception record analysis."""

from __future__ import annotations

from cyc.hir.nodes import HirCrefExpr, HirExpression, HirNameRef, HirRefExpr
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost

__all__: list[str] = [
    "ExceptionRecordQueryMixin",
    "expression_references_names",
]


def expression_references_names(
    host: ExceptionAnalysisHost,
    expression: HirExpression | None,
    names: set[str],
) -> bool:
    """Determine whether an expression tree references any name in a given set.

    Args:
        host: Exception analysis host providing HIR expression traversal.
        expression: Expression to inspect; an empty expression references no names.
        names: Set of names to recognize.

    Returns:
        ``True`` if the expression tree references any name in the set.
    """

    if not names or expression is None:
        return False
    return any(
        isinstance(node, HirNameRef)
        and node.name in names
        or isinstance(node, (HirRefExpr, HirCrefExpr))
        and expression_references_names(host, node.target, names)
        for node in host._walk_expressions(expression)
    )


class ExceptionRecordQueryMixin:
    """Provide record name reference queries to the exception lowering facade."""

    def _expr_references_names(
        self: ExceptionAnalysisHost,
        expression: HirExpression | None,
        names: set[str],
    ) -> bool:
        """Determine whether an expression tree references any name in a given set."""

        return expression_references_names(self, expression, names)
