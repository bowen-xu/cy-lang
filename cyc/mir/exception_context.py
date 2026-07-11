"""异常 ABI 迁移边界共享的上下文与 clean-vref 调用发射器。"""

from __future__ import annotations

from cyc.hir.nodes import HirFunction, HirUrefType
from cyc.mir.exception_abi import ExceptionLoweringMode
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["CleanVrefInvokeMixin", "ExceptionAbiContextMixin"]


class ExceptionAbiContextMixin:
    """封装异常 ABI 策略查询，避免调用方直接读取 MIR metadata。"""

    def _mir_function_uses_zero_cost_exception_abi(self, func: MirFunction) -> bool:
        mode = getattr(func, "exception_lowering_mode", ExceptionLoweringMode.ZERO_COST)
        if mode is None:
            mode = ExceptionLoweringMode.ZERO_COST
        return mode == ExceptionLoweringMode.ZERO_COST

    def _current_function_uses_zero_cost_exception_abi(self) -> bool:
        current_func = getattr(self, "_current_func", None)
        return (
            current_func is not None
            and self._mir_function_uses_zero_cost_exception_abi(current_func)
        )

    def _current_function_can_use_clean_dynamic_dispatch(self) -> bool:
        return self._current_function_uses_zero_cost_exception_abi()

    def _current_function_uses_zero_cost_call_cleanup(self) -> bool:
        uses_zero_cost = getattr(self, "_uses_zero_cost_exceptions", None)
        if not callable(uses_zero_cost) or not uses_zero_cost():
            return False
        return self._current_function_uses_zero_cost_exception_abi()

    def _call_site_uses_clean_value_param_abi(self, func: HirFunction | None) -> bool:
        if func is None:
            return True
        lowered_name = self._lowered_function_name(func)
        return not self._is_legacy_callable_storage_target_name(lowered_name)

    def _is_legacy_callable_storage_target_name(self, lowered_name: str) -> bool:
        return lowered_name in getattr(self, "_legacy_callable_storage_target_names", set())

    def _is_legacy_callable_storage_target(self, func: HirFunction) -> bool:
        lowered_name_fn = getattr(self, "_lowered_function_name", None)
        lowered_name = lowered_name_fn(func) if callable(lowered_name_fn) else func.name
        return self._is_legacy_callable_storage_target_name(lowered_name)

    def _function_is_unsupported_exception_abi_boundary(self, resolved: object) -> bool:
        supports_zero_cost = getattr(self, "_function_supports_zero_cost_fast_path", None)
        if supports_zero_cost is None or not isinstance(resolved, HirFunction):
            return False
        if resolved.name == "main":
            return False
        return not supports_zero_cost(resolved)


class CleanVrefInvokeMixin(ExceptionAbiContextMixin):
    """发射使用 clean ABI 且可展开异常的 vref 间接调用。"""

    def _emit_clean_vref_method_invoke(
        self,
        obj_var: MirVar,
        method: HirFunction,
        args: list[MirVar],
        result: MirVar,
    ) -> bool:
        """在当前 zero-cost EH 上下文中发射 clean-vref invoke。

        返回 False 表示当前调用点不需要 unwind 边，调用方应退回普通
        `VREF_CALL`；返回 True 时，本方法已经完整写入结果和异常控制流。
        """
        active_unwind_label = self._active_zero_cost_call_unwind_label()
        cleanup_unwind_label = None
        if active_unwind_label is None and self._zero_cost_function_needs_cleanup():
            cleanup_unwind_label = self._zero_cost_function_cleanup_unwind_label(force=True)
        unwind_label = active_unwind_label or cleanup_unwind_label
        if unwind_label is None:
            return False

        # 第一步：从 vref 中提取 erased object，保持 receiver 的动态身份。
        raw_obj = self._current_func.new_var("vref_obj")
        raw_obj.type = HirUrefType()
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=raw_obj,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value={"extract_raw_object": True}),
            )
        )

        # 第二步：按目标 interface 与方法 metadata 提取 clean ABI 函数指针。
        target_type = self._canonical_type(obj_var.type).inner
        fn_var = self._current_func.new_var("vref_fn")
        self._current_block.instructions.append(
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
        self._emit_zero_cost_invoke_call(
            callee=MirOperand(kind="var", value=fn_var),
            args=[raw_obj, *args],
            dest=result,
            return_type=result.type,
            unwind_label=unwind_label,
        )
        return True
