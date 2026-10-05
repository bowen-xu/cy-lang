"""异常 ABI 迁移边界共享的上下文与 clean-vref 调用发射器。"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol, cast

from cyc.hir.nodes import HirFunction, HirType, HirUrefType, HirVrefType
from cyc.hir.symbol_identity import FunctionCapability
from cyc.mir.exception_abi import ExceptionLoweringMode
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["CleanVrefInvokeMixin", "ExceptionAbiContextMixin"]


if TYPE_CHECKING:

    class ExceptionAbiContextHost(Protocol):
        """声明异常 ABI 上下文 fragment 消费的宿主能力。"""

        _current_func: MirFunction
        _legacy_callable_storage_target_names: set[str]

        def _uses_zero_cost_exceptions(self) -> bool: ...
        def _lowered_function_name(self, func: HirFunction) -> str: ...
        def _function_supports_zero_cost_fast_path(self, func: HirFunction) -> bool: ...
        def _mir_function_uses_zero_cost_exception_abi(
            self, func: MirFunction
        ) -> bool: ...
        def _current_function_uses_zero_cost_exception_abi(self) -> bool: ...
        def _current_function_can_use_clean_dynamic_dispatch(self) -> bool: ...
        def _current_function_uses_zero_cost_call_cleanup(self) -> bool: ...
        def _call_site_uses_clean_value_param_abi(
            self, func: HirFunction | None
        ) -> bool: ...
        def _is_legacy_callable_storage_target_name(self, lowered_name: str) -> bool: ...
        def _is_legacy_callable_storage_target(self, func: HirFunction) -> bool: ...
        def _function_is_unsupported_exception_abi_boundary(
            self, resolved: object
        ) -> bool: ...

    class CleanVrefInvokeHost(ExceptionAbiContextHost, Protocol):
        """声明 clean-vref invoke fragment 消费的宿主能力。"""

        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...

        def _active_zero_cost_call_unwind_label(self) -> str | None: ...
        def _zero_cost_function_needs_cleanup(self) -> bool: ...
        def _zero_cost_function_cleanup_unwind_label(
            self, *, force: bool = False
        ) -> str | None: ...
        def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
        def _emit_zero_cost_invoke_call(
            self,
            *,
            callee: MirOperand,
            args: list[MirVar],
            dest: MirVar,
            return_type: HirType | None,
            unwind_label: str,
        ) -> MirBasicBlock: ...

else:

    class ExceptionAbiContextHost:
        """运行时空基类；静态检查阶段由 exception ABI contract 替代。"""

    class CleanVrefInvokeHost:
        """运行时空基类；静态检查阶段由 clean-vref contract 替代。"""


def _mir_abi_checker(
    host: ExceptionAbiContextHost, func: MirFunction
) -> bool:
    """调用 host 的 MIR 异常 ABI 查询。"""

    # 跨职责 host contract。
    return host._mir_function_uses_zero_cost_exception_abi(  # pyright: ignore[reportPrivateUsage]
        func
    )


def _current_abi_checker(
    host: ExceptionAbiContextHost,
) -> Callable[[], bool]:
    """返回当前函数异常 ABI 查询器。"""

    return (
        # 跨职责 host contract。
        host._current_function_uses_zero_cost_exception_abi  # pyright: ignore[reportPrivateUsage]
    )


class ExceptionAbiContextMixin:
    """封装异常 ABI 策略查询，避免调用方直接读取 MIR metadata。"""

    def _mir_function_uses_zero_cost_exception_abi(
        self: ExceptionAbiContextHost, func: MirFunction
    ) -> bool:
        mode = func.exception_lowering_mode
        if mode is None:
            mode = ExceptionLoweringMode.ZERO_COST
        return mode == ExceptionLoweringMode.ZERO_COST

    def _current_function_uses_zero_cost_exception_abi(
        self: ExceptionAbiContextHost,
    ) -> bool:
        # 允许独立使用策略 mixin；root 尚未绑定函数时视为无上下文。
        try:
            # 跨职责 host contract。
            # 跨职责 host contract。
            current_func = self._current_func  # pyright: ignore[reportPrivateUsage]
        except AttributeError:
            current_func = None
        return (
            current_func is not None
            and _mir_abi_checker(self, current_func)
        )

    def _current_function_can_use_clean_dynamic_dispatch(
        self: ExceptionAbiContextHost,
    ) -> bool:
        return _current_abi_checker(self)()

    def _current_function_uses_zero_cost_call_cleanup(
        self: ExceptionAbiContextHost,
    ) -> bool:
        # 跨职责 host contract。
        if not self._uses_zero_cost_exceptions():  # pyright: ignore[reportPrivateUsage]
            return False
        return _current_abi_checker(self)()

    def _call_site_uses_clean_value_param_abi(
        self: ExceptionAbiContextHost, func: HirFunction | None
    ) -> bool:
        if func is None:
            return True
        # 跨职责 host contract。
        lowered_name = self._lowered_function_name(func)  # pyright: ignore[reportPrivateUsage]
        is_legacy_name = (
            # 跨职责 host contract。
            self._is_legacy_callable_storage_target_name  # pyright: ignore[reportPrivateUsage]
        )
        return not is_legacy_name(lowered_name)

    def _is_legacy_callable_storage_target_name(
        self: ExceptionAbiContextHost, lowered_name: str
    ) -> bool:
        legacy_targets = (
            # 跨职责 host contract。
            self._legacy_callable_storage_target_names  # pyright: ignore[reportPrivateUsage]
        )
        return lowered_name in legacy_targets

    def _is_legacy_callable_storage_target(
        self: ExceptionAbiContextHost, func: HirFunction
    ) -> bool:
        # 跨职责 host contract。
        lowered_name = self._lowered_function_name(func)  # pyright: ignore[reportPrivateUsage]
        # 跨职责 host contract。
        return self._is_legacy_callable_storage_target_name(  # pyright: ignore[reportPrivateUsage]
            lowered_name
        )

    def _function_is_unsupported_exception_abi_boundary(
        self: ExceptionAbiContextHost, resolved: object
    ) -> bool:
        if not isinstance(resolved, HirFunction):
            return False
        if resolved.symbol_identity.has(FunctionCapability.ENTRYPOINT):
            return False
        supports_fast_path = (
            # 跨职责 host contract。
            self._function_supports_zero_cost_fast_path  # pyright: ignore[reportPrivateUsage]
        )
        return not supports_fast_path(resolved)


class CleanVrefInvokeMixin(ExceptionAbiContextMixin):
    """发射使用 clean ABI 且可展开异常的 vref 间接调用。"""

    def _emit_clean_vref_method_invoke(
        self: CleanVrefInvokeHost,
        obj_var: MirVar,
        method: HirFunction,
        args: list[MirVar],
        result: MirVar,
    ) -> bool:
        """在当前 zero-cost EH 上下文中发射 clean-vref invoke。

        返回 False 表示当前调用点不需要 unwind 边，调用方应退回普通
        `VREF_CALL`；返回 True 时，本方法已经完整写入结果和异常控制流。
        """
        get_active_unwind_label = (
            # 跨职责 host contract。
            self._active_zero_cost_call_unwind_label  # pyright: ignore[reportPrivateUsage]
        )
        active_unwind_label = get_active_unwind_label()
        cleanup_unwind_label = None
        needs_cleanup = (
            # 跨职责 host contract。
            self._zero_cost_function_needs_cleanup  # pyright: ignore[reportPrivateUsage]
        )
        get_cleanup_unwind_label = (
            # 跨职责 host contract。
            self._zero_cost_function_cleanup_unwind_label  # pyright: ignore[reportPrivateUsage]
        )
        if active_unwind_label is None and needs_cleanup():
            cleanup_unwind_label = get_cleanup_unwind_label(
                force=True
            )
        unwind_label = active_unwind_label or cleanup_unwind_label
        if unwind_label is None:
            return False

        # 第一步：从 vref 中提取 erased object，保持 receiver 的动态身份。
        # 跨职责 host contract。
        raw_obj = self._current_func.new_var("vref_obj")  # pyright: ignore[reportPrivateUsage]
        raw_obj.type = HirUrefType()
        # 跨职责 host contract。
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
            MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=raw_obj,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value={"extract_raw_object": True}),
            )
        )

        # 第二步：按目标 interface 与方法 metadata 提取 clean ABI 函数指针。
        # 跨职责 host contract。
        target_type = self._canonical_type(  # pyright: ignore[reportPrivateUsage]
            cast(HirType | None, obj_var.type)
        )
        if not isinstance(target_type, HirVrefType):
            raise TypeError("clean-vref invoke requires a vref receiver")
        target_type = target_type.inner
        # 跨职责 host contract。
        fn_var = self._current_func.new_var("vref_fn")  # pyright: ignore[reportPrivateUsage]
        # 跨职责 host contract。
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
            MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=fn_var,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "extract_method_ptr": True,
                        "method": method,
                        "target_type": target_type,
                        "vref_abi": "clean",
                    },
                ),
            )
        )

        # 第三步：连接当前 cleanup/catch unwind 边，避免协议调用吞掉异常。
        # 跨职责 host contract。
        _ = self._emit_zero_cost_invoke_call(  # pyright: ignore[reportPrivateUsage]
            callee=MirOperand(kind="var", value=fn_var),
            args=[raw_obj, *args],
            dest=result,
            return_type=cast(HirType | None, result.type),
            unwind_label=unwind_label,
        )
        return True
