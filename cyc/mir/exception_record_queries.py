"""提供 exception record 分析共享的纯 HIR 查询。"""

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
    """判断表达式树是否引用指定名称集合。

    Args:
        host: 提供 HIR 表达式遍历能力的异常分析宿主。
        expression: 待检查的表达式；空表达式不引用任何名称。
        names: 需要识别的名称集合。

    Returns:
        表达式树引用集合中任一名称时返回 ``True``。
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
    """向 exception lowering facade 提供 record 名称引用查询。"""

    def _expr_references_names(
        self: ExceptionAnalysisHost,
        expression: HirExpression | None,
        names: set[str],
    ) -> bool:
        """判断表达式树是否引用指定名称集合。"""

        return expression_references_names(self, expression, names)
