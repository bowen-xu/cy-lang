"""维护 cleanup codegen 的普通/活动异常清理模式与 terminate 边界。

C++ 风格的析构契约要求：普通清理中第一个析构异常之后，其余成员必须继续
清理，但此时已有异常在传播；若再有析构抛出则立即 ``std::terminate``。为此
每个析构 wrapper 都有两种变体：

* 普通变体：析构失败后以活动变体继续清理剩余成员，再传播首个异常。
* 活动变体：不再续清理；任何子析构抛出都经 terminate landing 终止。

模式只在 wrapper body 与续清理路径内短暂置位，wrapper 名称携带模式后缀，
保证缓存中的同名函数始终对应同一种语义。
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from typing import TypeVar, cast

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.eh_codegen_contracts import EHIRLandingPadLike
from cyc.eh_abi import EH_TERMINATE_SYMBOL
from cyc.mir.eh import DEFAULT_EH_PERSONALITY

__all__: list[str] = ["ContainerCleanupUnwindModeMixin"]

_ACTIVE_UNWIND_SUFFIX = "_active_unwind"
_CleanupResult = TypeVar("_CleanupResult")


class ContainerCleanupUnwindModeMixin:
    """提供 cleanup 模式切换、terminate landing 与模式感知的析构调用。"""

    @contextmanager
    def _cleanup_unwind_mode(
        self: ContainerCleanupHost, active: bool
    ) -> Generator[None]:
        """在作用域内切换 cleanup 发射模式，并在退出时恢复。"""

        previous = self._replace_cleanup_active_unwind(active)
        try:
            yield
        finally:
            _ = self._replace_cleanup_active_unwind(previous)

    def _cleanup_variant_suffix(self: ContainerCleanupHost) -> str:
        """返回当前模式下析构 wrapper 名称必须携带的后缀。"""

        return _ACTIVE_UNWIND_SUFFIX if self._cleanup_active_unwind else ""

    def _active_cleanup_variant(
        self: ContainerCleanupHost,
        factory: Callable[[], _CleanupResult],
    ) -> _CleanupResult:
        """在活动异常清理模式下取得析构 wrapper 变体。"""

        with self._cleanup_unwind_mode(True):
            return factory()

    def _cleanup_terminate_block(self: ContainerCleanupHost) -> object:
        """返回当前 LLVM 函数共享的 catch-all terminate landing。"""

        function = self._current_function()
        cached = self._cleanup_terminate_blocks.get(function.name)
        if cached is not None:
            return cached
        saved_builder = self._builder
        block = self._append_basic_block(function, "cleanup_active_unwind_terminate")
        self._set_codegen_builder(self._ir_builder_at(block))
        landing = cast(
            EHIRLandingPadLike,
            self._landingpad(
                self._eh_landingpad_type(), name="cleanup_terminate_exception"
            ),
        )
        landing.add_clause(self._catch_clause(self._null(self._ptr_to(self._int8))))
        exception_pointer = self._extract_value(
            landing, 0, name="cleanup_terminate_exception_ptr"
        )
        # 绑定二次异常后再终止，terminate handler 可观察到触发终止的异常。
        _ = self._call(self._get_global(EH_TERMINATE_SYMBOL), [exception_pointer])
        _ = self._unreachable()
        self._set_codegen_builder(saved_builder)
        self._register_extra_personality_function(
            function.name, DEFAULT_EH_PERSONALITY
        )
        self._cleanup_terminate_blocks[function.name] = block
        return block

    def _call_cleanup(
        self: ContainerCleanupHost,
        function: object,
        args: Iterable[object],
    ) -> None:
        """按当前模式调用子析构；活动模式下二次异常经 terminate landing 终止。"""

        if not self._cleanup_active_unwind:
            _ = self._call(function, args)
            return
        unwind_block = self._cleanup_terminate_block()
        normal_block = self._append_basic_block(
            self._current_function(), "cleanup_active_unwind_next"
        )
        _ = self._invoke(function, args, normal_block, unwind_block)
        self._position_at_end(normal_block)
