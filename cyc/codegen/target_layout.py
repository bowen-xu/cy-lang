"""使用目标 LLVM 布局生成运行时对象大小。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol, cast

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike

__all__: list[str] = ["target_storage_size"]


class _TargetLayoutHost(Protocol):
    """生成目标布局表达式所需的最小 provider 能力。"""

    _int64: object

    def _ptr_to(self, typ: object) -> object: ...
    def _null(self, typ: object) -> object: ...
    def _const_i64(self, value: int) -> object: ...
    def _gep(
        self, pointer: object, indices: Iterable[object], *, name: str = ""
    ) -> object: ...
    def _ptrtoint(
        self, value: object, target_type: object, *, name: str = ""
    ) -> object: ...


def target_storage_size(
    host: _TargetLayoutHost, value_type: object
) -> ContainerIRValueLike:
    """生成目标类型一个元素的实际分配跨度。

    Args:
        host: 提供目标 LLVM 布局指令的 codegen 宿主。
        value_type: 需要计算存储跨度的 LLVM 类型。

    Returns:
        以字节为单位的 LLVM 整数值。
    """
    # 通过窄宿主契约复用 LLVM provider 的布局操作。
    pointer_type = host._ptr_to(value_type)  # pyright: ignore[reportPrivateUsage]  # 布局宿主契约
    pointer = host._null(pointer_type)  # pyright: ignore[reportPrivateUsage]  # 布局宿主契约
    one = host._const_i64(1)  # pyright: ignore[reportPrivateUsage]  # 布局宿主契约
    end = host._gep(pointer, [one])  # pyright: ignore[reportPrivateUsage]  # 布局宿主契约
    int_type = host._int64  # pyright: ignore[reportPrivateUsage]  # 布局宿主契约
    size = host._ptrtoint(end, int_type)  # pyright: ignore[reportPrivateUsage]  # 布局宿主契约
    return cast(ContainerIRValueLike, size)
