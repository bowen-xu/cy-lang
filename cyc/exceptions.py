"""语义分析与 MIR lowering 共享的异常层级元数据和纯函数。"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import TypeVar

__all__: list[str] = [
    "BUILTIN_EXCEPTIONS",
    "exception_class_matches",
    "exception_matches",
    "is_builtin_exception",
]

_ClassT = TypeVar("_ClassT")

BUILTIN_EXCEPTIONS: frozenset[str] = frozenset({
    "BaseException",
    "Exception",
    "TypeError",
    "ValueError",
    "RuntimeError",
    "StopIteration",
})

_EXCEPTION_BASES: dict[str, str | None] = {
    "BaseException": None,
    "Exception": "BaseException",
    "TypeError": "Exception",
    "ValueError": "Exception",
    "RuntimeError": "Exception",
    "StopIteration": "BaseException",
}


def is_builtin_exception(name: str) -> bool:
    """判断名称是否属于 Cy 内建异常集合。"""
    return name in BUILTIN_EXCEPTIONS


def exception_matches(raised: str, caught: str) -> bool:
    """判断 `except caught` 是否能捕获内建异常 `raised`。"""
    current: str | None = raised
    while current is not None:
        if current == caught:
            return True
        current = _EXCEPTION_BASES.get(current)
    return False


def exception_class_matches(
    raised_class: str,
    caught: str,
    classes: Mapping[str, _ClassT],
    direct_base_names: Callable[[_ClassT], Iterable[str]],
) -> bool:
    """判断用户异常类是否继承可被 `caught` 捕获的内建异常。

    Args:
        raised_class: 用户异常类名称。
        caught: except 子句或边界检查使用的内建异常名称。
        classes: 当前编译上下文可见的用户类表。
        direct_base_names: 从用户类对象读取直接名义基类名称的纯函数。

    Returns:
        用户类继承链首次到达的内建异常是否匹配 `caught`。循环或缺失的
        用户类节点会被安全忽略。
    """
    seen: set[str] = set()
    stack = [raised_class]
    while stack:
        class_name = stack.pop()
        if class_name in seen:
            continue
        seen.add(class_name)
        current_class = classes.get(class_name)
        if current_class is None:
            continue
        for base_name in direct_base_names(current_class):
            if base_name in BUILTIN_EXCEPTIONS:
                return exception_matches(base_name, caught)
            stack.append(base_name)
    return False
