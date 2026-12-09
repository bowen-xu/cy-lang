"""维护 cleanup codegen 的析构调用边界。

Python 风格的析构语义要求所有 ``__del__`` 在自身出口捕获并向 stderr 报告未捕获异常，
因此任何析构 wrapper 对调用方均不传播异常，不再维护 normal/active_unwind 双变体
与 ``cy_terminate`` 路径。此模块保留统一调用接口以兼容既有宿主契约。
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from typing import TypeVar

from cyc.codegen.container_cleanup_host import ContainerCleanupHost

__all__: list[str] = ["ContainerCleanupUnwindModeMixin"]

_CleanupResult = TypeVar("_CleanupResult")


class ContainerCleanupUnwindModeMixin:
    """提供统一的 cleanup 模式接口与直接析构调用辅助方法。"""

    @contextmanager
    def _cleanup_unwind_mode(
        self: ContainerCleanupHost, active: bool
    ) -> Generator[None]:
        """保持调用边界兼容；所有析构现均使用单一非终止路径。"""

        _ = active
        previous = self._replace_cleanup_active_unwind(False)
        try:
            yield
        finally:
            _ = self._replace_cleanup_active_unwind(previous)

    def _cleanup_variant_suffix(self: ContainerCleanupHost) -> str:
        """返回析构 wrapper 名称后缀（单一非终止语义下恒为空串）。"""

        return ""

    def _active_cleanup_variant(
        self: ContainerCleanupHost,
        factory: Callable[[], _CleanupResult],
    ) -> _CleanupResult:
        """返回唯一的析构 wrapper，不再生成活动异常重复变体。"""

        return factory()

    def _call_cleanup(
        self: ContainerCleanupHost,
        function: object,
        args: Iterable[object],
    ) -> None:
        """以普通 call 执行不传播异常的子析构。"""

        _ = self._call(function, args)
