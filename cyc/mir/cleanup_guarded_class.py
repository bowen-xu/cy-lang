"""MIR class cleanup guard 与覆盖写入前 cleanup。"""

from __future__ import annotations

from cyc.hir.nodes import HirArrayType, HirPrimitiveType, PrimitiveKind
from cyc.mir.cleanup_contract import (
    AggregateCleanupMetadata,
    ClassCleanupMetadata,
    CleanupEntry,
    CleanupLoweringContext,
    init_array_elem_guard_flags,
    mir_hir_type,
    required_class_cleanup_metadata,
    required_current_block,
    required_current_function,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["CleanupGuardedClassLoweringMixin"]


class CleanupGuardedClassLoweringMixin:
    """维护 class 初始化 guard，并在 storage 覆盖前执行 cleanup。"""

    def _new_cleanup_owner_flag(
        self: CleanupLoweringContext, variable_name: str, *, initialized: bool = True
    ) -> MirVar:
        """创建跨控制流的 owner 初始化标记。"""
        function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        flag = function.new_var(f"{variable_name}_initialized")
        flag.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        entry = function.entry_block or required_current_block(
            self._current_block  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        )
        index = 0
        while index < len(entry.instructions):
            instruction = entry.instructions[index]
            if (
                not isinstance(instruction, MirInstr)
                or instruction.opcode != Opcode.ALLOCA
            ):
                break
            index += 1
        entry.instructions.insert(index, MirInstr(opcode=Opcode.ALLOCA, dest=flag))
        entry.instructions.insert(
            index + 1,
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=False, type=mir_hir_type(flag)),
                rhs=MirOperand(kind="var", value=flag),
            ),
        )
        if initialized:
            self._store_class_cleanup_initialized_flag(flag, True)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        return flag

    def _register_initialized_class_cleanup(
        self: CleanupLoweringContext,
        variable_name: str,
        class_name: str,
        *,
        initialized: bool = True,
    ) -> None:
        """为局部 class 建立跨控制流的初始化状态。"""
        if self._dynamic_cleanup_stack is not None:  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            allocation = self._alloc_for_name(variable_name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            if allocation is not None and self._class_has_cleanup_effect(class_name):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                slot_var = self._dynamic_slot_var_for_alloc(allocation)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                if initialized:
                    self._emit_dynamic_cleanup_push(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                        ptr_var=allocation,
                        kind="class",
                        hir_type=mir_hir_type(allocation),
                        class_name=class_name,
                        owns_heap=False,
                        slot_var=slot_var,
                    )
                self._cleanup_vars.append(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                    CleanupEntry(
                        "class",
                        variable_name,
                        ClassCleanupMetadata(class_name, None),
                    )
                )
            return
        flag = self._new_cleanup_owner_flag(variable_name, initialized=initialized)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        self._cleanup_vars.append(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            CleanupEntry("class", variable_name, ClassCleanupMetadata(class_name, flag))
        )

    def _guard_class_cleanup_for_name(
        self: CleanupLoweringContext,
        variable_name: str,
    ) -> MirVar | None:
        # 跨职责 host contract。
        cleanup_vars = self._cleanup_vars  # pyright: ignore[reportPrivateUsage]
        for index in range(len(cleanup_vars) - 1, -1, -1):
            entry = cleanup_vars[index]
            if entry.kind != "class" or entry.variable_name != variable_name:
                continue
            metadata = required_class_cleanup_metadata(entry)
            if metadata.initialized_flag is not None:
                return metadata.initialized_flag

            # 跨职责 host contract。
            flag = self._alloc_bool(  # pyright: ignore[reportPrivateUsage]
                f"{variable_name}_initialized"
            )
            # 跨职责 host contract。
            self._store_class_cleanup_initialized_flag(  # pyright: ignore[reportPrivateUsage]
                flag, True
            )
            cleanup_vars[index] = CleanupEntry(
                kind="class",
                variable_name=variable_name,
                metadata=ClassCleanupMetadata(
                    class_name=metadata.class_name,
                    initialized_flag=flag,
                ),
            )
            return flag
        return None

    def _emit_registered_cleanup_before_store(
        self: CleanupLoweringContext,
        variable_name: str,
    ) -> MirVar | None:
        if self._dynamic_cleanup_stack is not None:  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            allocation = self._alloc_for_name(variable_name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            if allocation is not None:
                slot_var = self._dynamic_slot_vars.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                if slot_var is not None:
                    self._emit_dynamic_cleanup_destroy_slot(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                        slot_var, active_unwind=False
                    )
                    return None
        # 跨职责 host contract。
        cleanup_vars = self._cleanup_vars  # pyright: ignore[reportPrivateUsage]
        for entry in reversed(cleanup_vars):
            if entry.variable_name != variable_name:
                continue
            # 跨职责 host contract。
            allocation = self._alloc_for_name(  # pyright: ignore[reportPrivateUsage]
                variable_name
            )
            # 跨职责 host contract。
            if self._cleanup_owner_moved(  # pyright: ignore[reportPrivateUsage]
                entry.kind, allocation
            ):
                return None
            if entry.kind != "class":
                # 跨职责 host contract。
                self._emit_cleanup_entry(  # pyright: ignore[reportPrivateUsage]
                    entry
                )
                return None

            metadata = required_class_cleanup_metadata(entry)
            if metadata.initialized_flag is None:
                # 跨职责 host contract。
                self._emit_class_destructor(  # pyright: ignore[reportPrivateUsage]
                    variable_name, metadata.class_name
                )
                return None
            # 跨职责 host contract。
            self._emit_guarded_class_destructor(  # pyright: ignore[reportPrivateUsage]
                variable_name,
                metadata.class_name,
                metadata.initialized_flag,
            )
            # 跨职责 host contract。
            self._store_class_cleanup_initialized_flag(  # pyright: ignore[reportPrivateUsage]
                metadata.initialized_flag,
                False,
            )
            return metadata.initialized_flag
        return None

    def _mark_cleanup_owner_reinitialized(self: CleanupLoweringContext, variable_name: str) -> None:
        # 跨职责 host contract。
        allocation = self._alloc_for_name(  # pyright: ignore[reportPrivateUsage]
            variable_name
        )
        if allocation is not None:
            allocation.reset_cleanup_ownership_transfers()
            guard = self._array_elem_guard_state.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            if guard is not None:
                arr_type = self._canonical_type(mir_hir_type(allocation))  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                if isinstance(arr_type, HirArrayType):
                    flags_alloc, desc_alloc = guard
                    init_array_elem_guard_flags(
                        required_current_function(self._current_func),  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                        required_current_block(self._current_block),  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                        allocation,
                        flags_alloc,
                        desc_alloc,
                        arr_type,
                        self._array_static_size_value(arr_type),  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                    )
        if self._dynamic_cleanup_stack is not None and allocation is not None:  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            slot_var = self._dynamic_slot_vars.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            if slot_var is not None:
                for entry in reversed(self._cleanup_vars):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                    if entry.variable_name != variable_name:
                        continue
                    if entry.kind == "class":
                        class_meta = required_class_cleanup_metadata(entry)
                        self._emit_dynamic_cleanup_push(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                            ptr_var=allocation,
                            kind="class",
                            hir_type=mir_hir_type(allocation),
                            class_name=class_meta.class_name,
                            owns_heap=False,
                            slot_var=slot_var,
                        )
                    else:
                        value_type = (
                            entry.metadata.value_type
                            if isinstance(entry.metadata, AggregateCleanupMetadata)
                            else entry.metadata
                            if not isinstance(entry.metadata, str)
                            else mir_hir_type(allocation)
                        )
                        array_guard = (
                            self._array_elem_guard_state.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                            if entry.kind == "array"
                            else None
                        )
                        push_type = (
                            mir_hir_type(allocation)
                            if isinstance(value_type, ClassCleanupMetadata)
                            else value_type
                        )
                        self._emit_dynamic_cleanup_push(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                            ptr_var=array_guard[1] if array_guard is not None else allocation,
                            kind=entry.kind,
                            hir_type=push_type,
                            owns_heap=False,
                            guarded_elements=array_guard is not None,
                            slot_var=slot_var,
                        )
                    return
        for entry in reversed(self._cleanup_vars):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            if (
                entry.variable_name == variable_name
                and isinstance(entry.metadata, AggregateCleanupMetadata)
            ):
                self._store_class_cleanup_initialized_flag(entry.metadata.initialized_flag, True)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
                break

    def _store_class_cleanup_initialized_flag(
        self: CleanupLoweringContext,
        flag: MirVar | None,
        value: bool,
    ) -> None:
        if flag is None:
            return
        current_block = required_current_block(
            self._current_block  # pyright: ignore[reportPrivateUsage]  # 跨职责 host contract
        )
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(
                    kind="const",
                    value=value,
                    type=mir_hir_type(flag),
                ),
                rhs=MirOperand(kind="var", value=flag),
            )
        )

    def _emit_guarded_class_destructor(
        self: CleanupLoweringContext,
        variable_name: str,
        class_name: str | None,
        initialized_flag: MirVar,
    ) -> None:
        if class_name is None:
            return
        current_function = required_current_function(
            self._current_func  # pyright: ignore[reportPrivateUsage]  # 跨职责 host contract
        )
        current_block = required_current_block(
            self._current_block  # pyright: ignore[reportPrivateUsage]  # 跨职责 host contract
        )
        flag_value = current_function.new_var(f"{variable_name}_cleanup_initialized")
        flag_value.type = mir_hir_type(initialized_flag)
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=flag_value,
                lhs=MirOperand(kind="var", value=initialized_flag),
            )
        )

        cleanup_block = current_function.new_block(f"{variable_name}_guarded_cleanup")
        next_block = current_function.new_block("guarded_cleanup_next")
        current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(
                kind="const",
                value=(cleanup_block.label, next_block.label),
            ),
        )

        self._set_current_block(  # pyright: ignore[reportPrivateUsage]  # 跨职责 host contract
            cleanup_block
        )
        # 析构一旦开始，失败时不能再次清理同一 storage。
        # 跨职责 host contract。
        self._store_class_cleanup_initialized_flag(  # pyright: ignore[reportPrivateUsage]
            initialized_flag, False
        )
        self._emit_class_destructor(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup host
            variable_name, class_name
        )
        # 跨职责 host contract。
        active_block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]
        active_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=next_block.label),
        )
        self._set_current_block(  # pyright: ignore[reportPrivateUsage]  # 跨职责 host contract
            next_block
        )
