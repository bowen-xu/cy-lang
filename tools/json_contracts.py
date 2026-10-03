"""提供工具输出 JSON 值的共享类型收窄边界。"""

from __future__ import annotations

from typing import cast

__all__: list[str] = ["int_value", "object_items", "object_map"]


def object_map(value: object) -> dict[str, object]:
    """将 JSON object 收窄为字符串键的映射。"""
    if not isinstance(value, dict) or not all(
        isinstance(key, str) for key in cast(dict[object, object], value)
    ):
        return {}
    return cast(dict[str, object], value)


def object_items(value: object) -> tuple[object, ...]:
    """将 JSON array 收窄为只读对象序列。"""
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(cast(list[object] | tuple[object, ...], value))


def int_value(value: object, default: int = 0) -> int:
    """读取 JSON 整数；非法值返回默认值。"""
    if isinstance(value, (int, float, str)):
        try:
            return int(value)
        except ValueError:
            return default
    return default
