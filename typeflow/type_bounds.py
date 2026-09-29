"""TypeFlow 类型上界的无状态合并规则。"""

from __future__ import annotations

from typeflow.types import TypeKey

__all__: list[str] = ["join_top_bounds"]


def join_top_bounds(left: TypeKey | None, right: TypeKey | None) -> TypeKey | None:
    """合并两个兼容的类型上界。"""

    if left == right:
        return left
    if left is None or right is None:
        return None
    return None
