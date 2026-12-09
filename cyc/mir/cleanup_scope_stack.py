"""MIR scoped cleanup stack 与 control-flow cleanup lowering。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.cleanup_contract import (
    AggregateCleanupMetadata,
    CleanupEntry,
    CleanupKind,
    CleanupLoopInfo,
    CleanupLoweringContext,
    CleanupRangeContext,
    required_class_cleanup_metadata,
    required_current_block,
    required_current_function,
)
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = [
    "CleanupScopeLoweringOrchestrator",
    "CleanupScopeStackLoweringMixin",
]


def _required_cleanup_type(entry: CleanupEntry) -> HirType:
    """返回 cleanup 项必须携带的 HIR 类型 metadata。"""

    if isinstance(entry.metadata, AggregateCleanupMetadata):
        return entry.metadata.value_type
    if isinstance(entry.metadata, HirType):
        return entry.metadata
    raise TypeError(f"{entry.kind} cleanup requires HIR type metadata")


@dataclass(slots=True)
class CleanupScopeLoweringOrchestrator:
    """拥有 cleanup scope 与 loop-exit cleanup 的显式入口。"""

    host: CleanupLoweringContext

    def emit_pending_destructors(self) -> None:
        """为当前退出路径发射函数剩余的 ownership cleanup。"""

        CleanupScopeStackLoweringMixin._emit_pending_destructors(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # 兼容 cleanup mixin 的窄 host contract
            self.host
        )

    def enter_scope(self) -> None:
        """记录新 lexical scope 的 cleanup 起点。"""

        CleanupScopeStackLoweringMixin._enter_scope(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # 兼容 cleanup mixin 的窄 host contract
            self.host
        )

    def leave_scope(self) -> None:
        """离开 lexical scope 并逆序发射其 ownership cleanup。"""

        CleanupScopeStackLoweringMixin._leave_scope(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # 兼容 cleanup mixin 的窄 host contract
            self.host
        )

    def loop_info(
        self,
        merge_label: str,
        continue_label: str,
    ) -> CleanupLoopInfo:
        """创建携带 cleanup 起点的 loop control-flow metadata。"""

        return cast(
            CleanupLoopInfo,
            CleanupScopeStackLoweringMixin._loop_info(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # 兼容 cleanup mixin 的窄 host contract
                self.host,
                merge_label,
                continue_label,
            ),
        )

    def emit_control_flow_cleanup(self, loop_info: CleanupLoopInfo) -> None:
        """在 break/continue 边界发射离开 loop 所需的 cleanup。"""

        CleanupScopeStackLoweringMixin._emit_control_flow_cleanup(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # 兼容 cleanup mixin 的窄 host contract
            self.host, loop_info
        )

    def emit_temp_cleanup_entries(
        self,
        entries: Sequence[CleanupEntry],
        *,
        active_unwind: bool = False,
    ) -> None:
        """逆序清理给定条目中的编译器临时值，保留用户变量存活。"""

        CleanupScopeStackLoweringMixin._emit_temp_cleanup_entries(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # 兼容 cleanup mixin 的窄 host contract
            self.host, entries, active_unwind=active_unwind
        )

    def emit_single_temp_cleanup(self, temp_name: str) -> None:
        """清理并移除单个编译器临时值（不波及循环体内新建的用户变量）。"""

        CleanupScopeStackLoweringMixin._emit_single_temp_cleanup(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # 兼容 cleanup mixin 的窄 host contract
            self.host, temp_name
        )


class CleanupScopeStackLoweringMixin:
    """维护作用域 cleanup 栈并按所有权状态逆序发出清理。"""

    if TYPE_CHECKING:

        @property
        def _active_cleanup_range_context(self) -> CleanupRangeContext | None: ...

        @_active_cleanup_range_context.setter
        def _active_cleanup_range_context(
            self, _value: CleanupRangeContext | None
        ) -> None: ...

    def _set_active_cleanup_range_context(
        self, value: CleanupRangeContext | None
    ) -> None:
        """安装递归 cleanup emission 的当前范围。"""

        self._active_cleanup_range_context = value

    def _emit_pending_destructors(self: CleanupLoweringContext) -> None:
        current_func = cast(MirFunction | None, self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        current_block = cast(MirBasicBlock | None, self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        if current_func is None or current_block is None:
            return
        if self._dynamic_cleanup_stack is not None:  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            active_unwind = (
                self._emitting_zero_cost_cleanup_landing  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
                or self._propagating_exception_cleanup  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            )
            self._emit_dynamic_cleanup_drain(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
                mark=None,
                active_unwind=active_unwind,
            )
            current_block = self._current_block  # pyright: ignore[reportPrivateUsage]  # cleanup 可能切换 block
            current_block.cleanup_emitted_start = 0
            return
        self._emit_cleanup_range(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            0, len(self._cleanup_vars)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        )
        # 退出只终结当前路径；保留词法栈以便其他分支生成自己的清理。
        current_block = self._current_block  # pyright: ignore[reportPrivateUsage]  # cleanup 可能切换 block
        current_block.cleanup_emitted_start = 0

    def _enter_scope(self: CleanupLoweringContext) -> None:
        self._scope_stack.append(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            len(self._cleanup_vars)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        )

    def _emit_temp_cleanup_entries(
        self: CleanupLoweringContext,
        entries: Sequence[CleanupEntry],
        *,
        active_unwind: bool = False,
    ) -> None:
        """逆序清理给定切片中以 ``%`` 开头的编译器临时值，保留用户变量。"""

        for entry in reversed(entries):
            if not entry.variable_name.startswith("%"):
                continue
            current_block = cast(MirBasicBlock | None, self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            if current_block is None or current_block.terminator is not None:
                break
            allocation = self._alloc_for_name(entry.variable_name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            if self._cleanup_owner_moved(entry.kind, allocation):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
                continue
            if self._dynamic_cleanup_stack is not None:  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
                if allocation is None:
                    continue
                slot_var = self._dynamic_slot_vars.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
                if slot_var is not None:
                    self._emit_dynamic_cleanup_destroy_slot(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
                        slot_var, active_unwind=active_unwind
                    )
            else:
                self._emit_cleanup_entry(entry)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract

    def _emit_single_temp_cleanup(
        self: CleanupLoweringContext,
        temp_name: str,
    ) -> None:
        """清理并移除单个编译器临时值（例如循环临时迭代器）。"""

        target_entry: CleanupEntry | None = None
        for index in range(len(self._cleanup_vars) - 1, -1, -1):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            if self._cleanup_vars[index].variable_name == temp_name:  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
                target_entry = self._cleanup_vars.pop(index)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
                break
        if target_entry is None:
            return
        current_block = cast(MirBasicBlock | None, self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        if current_block is None or current_block.terminator is not None:
            return
        active_unwind = (
            self._emitting_zero_cost_cleanup_landing  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            or self._propagating_exception_cleanup  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        )
        self._emit_temp_cleanup_entries(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            [target_entry], active_unwind=active_unwind
        )

    def _leave_scope(self: CleanupLoweringContext) -> None:
        current_block = cast(MirBasicBlock | None, self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        if not self._scope_stack or current_block is None:  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            return
        saved_length = self._scope_stack.pop()  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        current_length = len(self._cleanup_vars)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        if current_length <= saved_length:
            return
        # 用户变量统一归属函数作用域，离开控制流块时只清理编译器临时值（以 % 开头）。
        tail = self._cleanup_vars[saved_length:current_length]  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        user_entries = [
            entry for entry in tail if not entry.variable_name.startswith("%")
        ]
        temp_entries = [
            entry for entry in tail if entry.variable_name.startswith("%")
        ]
        self._cleanup_vars[saved_length:current_length] = user_entries  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        if not temp_entries:
            return
        cleaned_start = current_block.cleanup_emitted_start
        already_cleaned = (
            current_block.terminator is not None
            and cleaned_start is not None
            and cleaned_start <= saved_length
        )
        if current_block.terminator is not None or already_cleaned:
            return
        active_unwind = (
            self._emitting_zero_cost_cleanup_landing  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            or self._propagating_exception_cleanup  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        )
        self._emit_temp_cleanup_entries(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            temp_entries, active_unwind=active_unwind
        )

    def _loop_info(
        self: CleanupLoweringContext,
        merge_label: str,
        continue_label: str,
    ) -> CleanupLoopInfo:
        info: CleanupLoopInfo = {
            "merge": merge_label,
            "continue": continue_label,
            "cleanup_start": len(self._cleanup_vars),  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            "break_emitted": False,
        }
        return info

    def _emit_control_flow_cleanup(
        self: CleanupLoweringContext, loop_info: CleanupLoopInfo
    ) -> None:
        current_block = cast(MirBasicBlock | None, self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        if current_block is None:
            return
        start = loop_info["cleanup_start"]
        end = len(self._cleanup_vars)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        if end <= start:
            return
        # break/continue 仅清理循环体内的编译器临时值，用户变量存活至覆盖或函数退出。
        temp_entries = [
            entry
            for entry in self._cleanup_vars[start:end]  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            if entry.variable_name.startswith("%")
        ]
        if not temp_entries:
            return
        self._emit_temp_cleanup_entries(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            temp_entries, active_unwind=False
        )
        current_block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # cleanup 可改变当前块
        previous = current_block.cleanup_emitted_start
        current_block.cleanup_emitted_start = (
            start if previous is None else min(previous, start)
        )

    def _emit_cleanup_range(self: CleanupLoweringContext, start: int, end: int) -> None:
        for index in range(end - 1, start - 1, -1):
            entry = self._cleanup_vars[index]  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            allocation = self._alloc_for_name(entry.variable_name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            if self._cleanup_owner_moved(entry.kind, allocation):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
                continue
            previous_context = self._active_cleanup_range_context  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            # Protocol property is implemented by the session facade; this write
            # temporarily narrows the cleanup range for recursive emission.
            context = (start, index)
            self._set_active_cleanup_range_context(context)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            try:
                self._emit_cleanup_entry(entry)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            finally:
                self._set_active_cleanup_range_context(previous_context)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract

    def _emit_guarded_aggregate_cleanup(
        self: CleanupLoweringContext,
        entry: CleanupEntry,
        metadata: AggregateCleanupMetadata,
    ) -> None:
        """析构开始前撤销当前 owner，避免异常展开时重复清理。"""
        function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        active = function.new_var("aggregate_cleanup_initialized")
        active.type = metadata.initialized_flag.type
        block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=active,
                lhs=MirOperand(kind="var", value=metadata.initialized_flag),
            )
        )
        cleanup = function.new_block("aggregate_guarded_cleanup")
        done = function.new_block("aggregate_guarded_done")
        block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=active),
            rhs=MirOperand(kind="const", value=(cleanup.label, done.label)),
        )
        self._set_current_block(cleanup)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        self._store_class_cleanup_initialized_flag(metadata.initialized_flag, False)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        self._emit_cleanup_entry(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            CleanupEntry(entry.kind, entry.variable_name, metadata.value_type)
        )
        required_current_block(self._current_block).terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=done.label)
        )
        self._set_current_block(done)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主

    def _emit_cleanup_entry(self: CleanupLoweringContext, entry: CleanupEntry) -> None:
        if isinstance(entry.metadata, AggregateCleanupMetadata):
            self._emit_guarded_aggregate_cleanup(entry, entry.metadata)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            return
        if entry.kind == "class":
            metadata = required_class_cleanup_metadata(entry)
            if metadata.initialized_flag is None:
                self._emit_class_destructor(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
                    entry.variable_name,
                    metadata.class_name,
                )
            else:
                self._emit_guarded_class_destructor(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
                    entry.variable_name,
                    metadata.class_name,
                    metadata.initialized_flag,
                )
            return

        if entry.kind == "type_object_owned_result":
            self._emit_type_object_owned_result_free(entry.variable_name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            return

        value_type = _required_cleanup_type(entry)
        if entry.kind == "variant":
            if not is_variant_family_type(value_type):
                raise TypeError("variant cleanup requires variant type metadata")
            variant_type = value_type
            self._emit_variant_destructor(entry.variable_name, variant_type)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        elif entry.kind == "tuple":
            if not isinstance(value_type, HirTupleType):
                raise TypeError("tuple cleanup requires tuple type metadata")
            self._emit_tuple_destructor(entry.variable_name, value_type)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        elif entry.kind == "list":
            if not isinstance(value_type, (HirListType, HirDictType, HirSetType)):
                raise TypeError("container cleanup requires container type metadata")
            self._emit_container_free(entry.variable_name, "list", value_type)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        elif entry.kind == "dict":
            if not isinstance(value_type, (HirListType, HirDictType, HirSetType)):
                raise TypeError("container cleanup requires container type metadata")
            self._emit_container_free(entry.variable_name, "dict", value_type)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        elif entry.kind == "set":
            if not isinstance(value_type, (HirListType, HirDictType, HirSetType)):
                raise TypeError("container cleanup requires container type metadata")
            self._emit_container_free(entry.variable_name, "set", value_type)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        elif entry.kind == "array":
            if not isinstance(value_type, HirArrayType):
                raise TypeError("array cleanup requires array type metadata")
            self._emit_array_destructor(entry.variable_name, value_type)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        elif entry.kind == "callable":
            if not isinstance(value_type, HirFuncType):
                raise TypeError("callable cleanup requires function type metadata")
            self._emit_callable_free(entry.variable_name, value_type)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        elif entry.kind == "iterator":
            self._emit_iterator_free(entry.variable_name, value_type)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        elif entry.kind == "dict_view":
            self._emit_dict_view_free(entry.variable_name, value_type)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract

    def _cleanup_range_has_effect(
        self: CleanupLoweringContext, start: int, end: int
    ) -> bool:
        bounded_end = min(end, len(self._cleanup_vars))  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        if bounded_end <= start:
            return False
        return any(
            self._cleanup_entry_has_effect(entry)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            for entry in self._cleanup_vars[start:bounded_end]  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        )

    def _cleanup_entry_has_effect(
        self: CleanupLoweringContext, entry: CleanupEntry
    ) -> bool:
        allocation = self._alloc_for_name(entry.variable_name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        if self._cleanup_owner_moved(entry.kind, allocation):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
            return False
        if entry.kind == "class":
            class_name = required_class_cleanup_metadata(entry).class_name
            return class_name is not None and self._class_has_cleanup_effect(class_name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup-scope host contract
        return True

    def _cleanup_owner_moved(
        self: CleanupLoweringContext,
        kind: CleanupKind,
        allocation: MirVar | None,
    ) -> bool:
        if allocation is None:
            return False
        if kind == "list":
            return allocation.cleanup_ownership_was_moved("list")
        if kind == "dict":
            return allocation.cleanup_ownership_was_moved("dict")
        if kind == "set":
            return allocation.cleanup_ownership_was_moved("set")
        if kind == "array":
            return allocation.cleanup_ownership_was_moved("array")
        if kind == "variant":
            return allocation.cleanup_ownership_was_moved("variant")
        if kind == "class":
            return allocation.cleanup_ownership_was_moved("class")
        if kind == "iterator":
            return allocation.cleanup_ownership_was_moved("iterator")
        if kind == "callable":
            return allocation.callable_environment_was_moved
        if kind == "tuple":
            return allocation.tuple_environment_was_moved
        return False
