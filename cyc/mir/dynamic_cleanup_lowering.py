"""MIR 动态运行时 cleanup stack 的统一操作与堆临时对象回滚 lowering。"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from cyc.eh_abi import (
    EH_CLEANUP_STACK_DESTROY_SLOT_SYMBOL,
    EH_CLEANUP_STACK_DRAIN_AND_DESTROY_SYMBOL,
    EH_CLEANUP_STACK_DRAIN_SYMBOL,
)
from cyc.hir.nodes import HirPrimitiveType, HirType, HirUrefType, PrimitiveKind
from cyc.mir.cleanup_contract import (
    CleanupKind,
    CleanupLoweringContext,
    mir_callable_storage_abi,
    required_current_block,
    required_current_function,
)
from cyc.mir.dynamic_cleanup import DynamicCleanupPushPayload
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirBeginCatchInstr,
    MirCatchClause,
    MirLandingPad,
    MirResumeTerminator,
    MirRethrowTerminator,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["DynamicCleanupLoweringMixin"]


def _i64_type() -> HirPrimitiveType:
    return HirPrimitiveType(kind=PrimitiveKind.INT64)


def _materialize_i64_const(
    host: CleanupLoweringContext,
    value: int,
    prefix: str,
) -> MirVar:
    """将 i64 常量物化为可供 ``_emit_call_or_invoke`` 传递的 MIR 变量。"""

    function = required_current_function(host._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
    block = required_current_block(host._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
    var = function.new_var(prefix)
    var.type = _i64_type()
    block.instructions.append(
        MirInstr(
            opcode=Opcode.ADD,
            dest=var,
            lhs=MirOperand(kind="const", value=value, type=_i64_type()),
            rhs=MirOperand(kind="const", value=0, type=_i64_type()),
        )
    )
    return var


class DynamicCleanupLoweringMixin:
    """封装函数级 ``cy_cleanup_stack`` 的初始化、压栈、撤销、单槽析构与区域排空。"""

    _dynamic_cleanup_stack: MirVar | None = None
    _dynamic_temp_region_depth: int = 0

    def _init_dynamic_cleanup_stack(self: CleanupLoweringContext) -> None:
        """在函数入口创建并初始化运行期动态 cleanup stack。"""

        function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        stack_var = function.new_var("dynamic_cleanup_stack")
        stack_var.type = HirUrefType()
        block.instructions.append(
            MirInstr(opcode=Opcode.CLEANUP_STACK_INIT, dest=stack_var)
        )
        self._dynamic_cleanup_stack = stack_var  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主

    @contextmanager
    def _dynamic_temp_allocation_region(
        self: CleanupLoweringContext,
    ) -> Generator[None]:
        """进入循环条件或短路 RHS 区域，使临时对象按堆存储并按构造顺序登记。"""

        self._dynamic_temp_region_depth += 1  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        try:
            yield
        finally:
            self._dynamic_temp_region_depth -= 1  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主

    def _dynamic_slot_var_for_alloc(
        self: CleanupLoweringContext,
        alloc: MirVar,
    ) -> MirVar:
        """获取或创建在函数入口初始化为 -1 的槽位 ID 变量。"""

        existing = self._dynamic_slot_vars.get(alloc.name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        if existing is not None:
            return existing
        function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        slot_var = function.new_var(f"{alloc.name.lstrip('%')}_cleanup_slot")
        slot_var.type = _i64_type()
        entry = function.entry_block or required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        insert_at = 0
        while insert_at < len(entry.instructions):
            instruction = entry.instructions[insert_at]
            if (
                not isinstance(instruction, MirInstr)
                or instruction.opcode != Opcode.ALLOCA
            ):
                break
            insert_at += 1
        entry.instructions.insert(
            insert_at, MirInstr(opcode=Opcode.ALLOCA, dest=slot_var)
        )
        entry.instructions.insert(
            insert_at + 1,
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=-1, type=_i64_type()),
                rhs=MirOperand(kind="var", value=slot_var),
            ),
        )
        self._dynamic_slot_vars[alloc.name] = slot_var  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        return slot_var

    def _emit_dynamic_cleanup_mark(self: CleanupLoweringContext) -> MirVar:
        """记录当前运行期 cleanup stack 水位。"""

        stack_var = self._dynamic_cleanup_stack  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        if stack_var is None:
            raise RuntimeError("dynamic cleanup stack is not active")
        function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        mark_var = function.new_var("dynamic_cleanup_mark")
        mark_var.type = _i64_type()
        block.instructions.append(
            MirInstr(
                opcode=Opcode.CLEANUP_STACK_MARK,
                dest=mark_var,
                lhs=MirOperand(kind="var", value=stack_var),
            )
        )
        return mark_var

    def _emit_dynamic_cleanup_push(
        self: CleanupLoweringContext,
        *,
        ptr_var: MirVar,
        kind: CleanupKind,
        hir_type: HirType | None,
        class_name: str | None = None,
        owns_heap: bool = False,
        guarded_elements: bool = False,
        guarded_fields: bool = False,
        slot_var: MirVar | None = None,
    ) -> MirVar | None:
        """将已成功构造的对象压入动态 cleanup stack，并可选写入其槽位 ID 变量。"""

        stack_var = self._dynamic_cleanup_stack  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        if stack_var is None:
            return None
        function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        slot_id_val = function.new_var("dynamic_slot_id")
        slot_id_val.type = _i64_type()
        payload = DynamicCleanupPushPayload(
            ptr_var=ptr_var,
            kind=kind,
            hir_type=hir_type,
            class_name=class_name,
            owns_heap=owns_heap,
            guarded_elements=guarded_elements,
            guarded_fields=guarded_fields,
            callable_abi=ptr_var.callable_abi,
            callable_storage_abi=mir_callable_storage_abi(ptr_var),
            tuple_elem_callable_abis=ptr_var.tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=ptr_var.tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=ptr_var.tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=ptr_var.tuple_elem_dict_value_callable_abis,
        )
        block.instructions.append(
            MirInstr(
                opcode=Opcode.CLEANUP_STACK_PUSH,
                dest=slot_id_val,
                lhs=MirOperand(kind="var", value=stack_var),
                rhs=MirOperand(kind="const", value=payload),
            )
        )
        if slot_var is not None:
            block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=slot_id_val),
                    rhs=MirOperand(kind="var", value=slot_var),
                )
            )
        return slot_id_val

    def _emit_dynamic_cleanup_deactivate_for_alloc(
        self: CleanupLoweringContext,
        alloc: MirVar,
    ) -> None:
        """在所有权转移前撤销对应存储槽的动态 cleanup 注册。"""

        stack_var = self._dynamic_cleanup_stack  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        if stack_var is None:
            return
        slot_var = self._dynamic_slot_vars.get(alloc.name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        if slot_var is None:
            return
        block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        block.instructions.append(
            MirInstr(
                opcode=Opcode.CLEANUP_STACK_DEACTIVATE,
                lhs=MirOperand(kind="var", value=stack_var),
                rhs=MirOperand(kind="var", value=slot_var),
            )
        )

    def _emit_dynamic_cleanup_destroy_slot(
        self: CleanupLoweringContext,
        slot_var: MirVar,
        *,
        active_unwind: bool = False,
    ) -> None:
        """原位销毁指定槽位持有的当前活动对象（若尚未初始化则为空操作）。"""

        stack_var = self._dynamic_cleanup_stack  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        if stack_var is None:
            return
        function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        mode_var = _materialize_i64_const(
            self, 1 if active_unwind else 0, "cleanup_slot_mode"
        )
        result = function.new_var("destroy_slot_call")
        if active_unwind or not self._uses_zero_cost_exceptions():  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            block.instructions.append(
                MirInstr(
                    opcode=Opcode.CALL,
                    dest=result,
                    lhs=MirOperand(kind="const", value=EH_CLEANUP_STACK_DESTROY_SLOT_SYMBOL),
                    rhs=MirOperand(kind="const", value=[stack_var, slot_var, mode_var]),
                )
            )
            return
        _ = self._emit_call_or_invoke(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            callee=MirOperand(kind="const", value=EH_CLEANUP_STACK_DESTROY_SLOT_SYMBOL),
            args=[stack_var, slot_var, mode_var],
            dest=result,
            return_type=None,
            may_unwind_for_cleanup=True,
        )

    def _emit_dynamic_cleanup_drain(
        self: CleanupLoweringContext,
        *,
        mark: MirVar | None,
        active_unwind: bool,
    ) -> None:
        """按 LIFO 逆序排空动态 cleanup stack 至指定水位（或排空并释放整个栈）。"""

        stack_var = self._dynamic_cleanup_stack  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        if stack_var is None:
            return
        function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        mode_var = _materialize_i64_const(
            self, 1 if active_unwind else 0, "cleanup_drain_mode"
        )
        result = function.new_var("drain_cleanup_call")
        if mark is None:
            callee = MirOperand(
                kind="const", value=EH_CLEANUP_STACK_DRAIN_AND_DESTROY_SYMBOL
            )
            args = [stack_var, mode_var]
        else:
            callee = MirOperand(kind="const", value=EH_CLEANUP_STACK_DRAIN_SYMBOL)
            args = [stack_var, mark, mode_var]

        if active_unwind or not self._uses_zero_cost_exceptions():  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            block.instructions.append(
                MirInstr(
                    opcode=Opcode.CALL,
                    dest=result,
                    lhs=callee,
                    rhs=MirOperand(kind="const", value=args),
                )
            )
            return

        if mark is None:
            # drain_and_destroy 已在内部排空全部栈项并释放缓冲区；仅在外围存在
            # 显式 catch/main_uncaught 或构造器字段清理时建立 unwind 边。
            unwind_label = self._active_zero_cost_call_unwind_label()  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            if unwind_label is None and self._constructor_cleanup_has_initialized_fields():  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                unwind_label = self._zero_cost_function_cleanup_unwind_label()  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            _ = self._emit_call_or_invoke(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                callee=callee,
                args=args,
                dest=result,
                return_type=None,
                unwind_label=unwind_label,
                may_unwind_for_cleanup=False,
            )
            return

        _ = self._emit_call_or_invoke(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            callee=callee,
            args=args,
            dest=result,
            return_type=None,
            may_unwind_for_cleanup=True,
        )

    def _build_heap_temp_ctor_rollback_landing(
        self: CleanupLoweringContext,
        temp_ptr: MirVar,
    ) -> str:
        """为堆临时对象的构造器调用建立失败释放原始内存的 unwind landingpad。"""

        function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        outer_unwind = self._active_zero_cost_call_unwind_label()  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        if outer_unwind is None:
            outer_unwind = self._zero_cost_function_cleanup_unwind_label()  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        rollback_block = function.new_block("heap_temp_ctor_rollback")
        landing_pad = MirLandingPad(
            label=rollback_block.label,
            cleanup=True,
            catches=[]
            if outer_unwind is None
            else [
                MirCatchClause(
                    type_name=None,
                    type_id=None,
                    target_label=rollback_block.label,
                )
            ],
        )
        landing_pad.result = MirVar(name=f"%{rollback_block.label}_lp")
        function.locals.append(landing_pad.result)
        function.landing_blocks[rollback_block.label] = landing_pad
        if function.personality is None:
            function.personality = DEFAULT_EH_PERSONALITY

        saved_block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        self._set_current_block(rollback_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        caught_exception: MirVar | None = None
        if outer_unwind is not None:
            caught_exception = function.new_var(f"{rollback_block.label}_exception")
            caught_exception.type = HirUrefType()
            rollback_block.instructions.append(
                MirBeginCatchInstr(
                    landing_pad=landing_pad.result,
                    dest=caught_exception,
                )
            )
        rollback_block.instructions.append(
            MirInstr(
                opcode=Opcode.HEAP_DEALLOC_TEMP,
                lhs=MirOperand(kind="var", value=temp_ptr),
            )
        )
        if outer_unwind is not None and caught_exception is not None:
            rollback_block.terminator = MirRethrowTerminator(
                caught_exception=caught_exception,
                unwind_label=outer_unwind,
            )
        else:
            rollback_block.terminator = MirResumeTerminator(
                landing_pad=landing_pad.result
            )
        self._set_current_block(saved_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        return rollback_block.label
