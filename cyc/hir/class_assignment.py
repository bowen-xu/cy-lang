"""Class value assignment 的已解析 HIR metadata 契约。"""

from __future__ import annotations

from typing import TypeAlias

from cyc.hir.nodes import HirAssign, HirFunction, HirParam, HirVarDecl

__all__: list[str] = [
    "ClassAssignmentOwner",
    "clear_resolved_class_assignment",
    "resolved_class_assign_function",
]


ClassAssignmentOwner: TypeAlias = HirAssign | HirParam | HirVarDecl


def clear_resolved_class_assignment(owner: ClassAssignmentOwner) -> None:
    """清理随类型推断产生的 class assignment 调用及实参。

    Args:
        owner: 即将按新类型重新推断的参数、声明或赋值节点。
    """

    owner.class_assign_function = None
    owner.class_assign_arguments = []


def resolved_class_assign_function(
    owner: ClassAssignmentOwner,
) -> HirFunction | None:
    """收窄 HIR 节点上的已解析 ``__assign__`` 函数。

    Args:
        owner: 可携带 class assignment metadata 的声明或赋值节点。

    Returns:
        前端解析出的 HIR 函数；节点无 class assignment 时返回 ``None``。
    """

    function = owner.class_assign_function
    return function if isinstance(function, HirFunction) else None
