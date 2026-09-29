"""Cy HIR 动态元数据的集中兼容边界。"""

from __future__ import annotations

from typing import cast

__all__: list[str] = ["optional_attribute"]


def optional_attribute(node: object, name: str, default: object | None = None) -> object | None:
    """读取外部 HIR 的可选字段。

    Args:
        node: 外部 HIR 节点或元数据对象。
        name: 允许读取的字段名。
        default: 字段不存在时返回的默认值。

    Returns:
        字段值，或字段不存在时的默认值。

    Note:
        Cy HIR 在不同语义阶段和兼容版本中可能提供不同的可选字段；所有
        动态访问集中在此 adapter 边界，TypeFlow 核心只消费已转换的值。
    """

    try:
        return cast(object, getattr(node, name))
    except AttributeError:
        return default
