"""Cy HIR 动态元数据的集中兼容边界。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal, cast, overload

from typeflow.adapters.hir import UnsupportedHIRNode

__all__: list[str] = ["metadata_sequence", "metadata_tuple", "optional_attribute"]


def metadata_sequence(value: object, owner: object) -> tuple[object, ...]:
    """Validate and materialize one external metadata sequence."""

    if isinstance(value, str) or not isinstance(value, Iterable):
        raise UnsupportedHIRNode(owner)
    return tuple(value)


@overload
def metadata_tuple(
    value: object, size: Literal[2], owner: object
) -> tuple[object, object]:
    """验证并返回二元 metadata。"""

    raise NotImplementedError


@overload
def metadata_tuple(
    value: object, size: Literal[3], owner: object
) -> tuple[object, object, object]:
    """验证并返回三元 metadata。"""

    raise NotImplementedError


@overload
def metadata_tuple(
    value: object, size: Literal[4], owner: object
) -> tuple[object, object, object, object]:
    """验证并返回四元 metadata。"""

    raise NotImplementedError


@overload
def metadata_tuple(
    value: object, size: Literal[5], owner: object
) -> tuple[object, object, object, object, object]:
    """验证并返回五元 metadata。"""

    raise NotImplementedError


def metadata_tuple(value: object, size: int, owner: object) -> tuple[object, ...]:
    """Validate one fixed-width external metadata tuple."""

    items = metadata_sequence(value, owner)
    if len(items) != size:
        raise UnsupportedHIRNode(owner)
    return items


def optional_attribute(
    node: object, name: str, default: object | None = None
) -> object | None:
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
