"""MIR class cleanup guard 与覆盖写入前 cleanup。"""

from __future__ import annotations

from typing import override

from cyc.mir.cleanup_contract import (
    ClassCleanupMetadata,
    CleanupEntry,
    CleanupLoweringContext,
    mir_hir_type,
    required_class_cleanup_metadata,
    required_current_block,
    required_current_function,
)
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["CleanupGuardedClassLoweringMixin"]


class CleanupGuardedClassLoweringMixin(
    CleanupLoweringContext,
):
    """维护 class 初始化 guard，并在 storage 覆盖前执行 cleanup。"""

    _current_block: MirBasicBlock | None

    @override
    def _guard_class_cleanup_for_name(
        self,
        variable_name: str,
    ) -> MirVar | None:
        for index in range(len(self._cleanup_vars) - 1, -1, -1):
            entry = self._cleanup_vars[index]
            if entry.kind != "class" or entry.variable_name != variable_name:
                continue
            metadata = required_class_cleanup_metadata(entry)
            if metadata.initialized_flag is not None:
                return metadata.initialized_flag

            flag = self._alloc_bool(f"{variable_name}_initialized")
            self._store_class_cleanup_initialized_flag(flag, True)
            self._cleanup_vars[index] = CleanupEntry(
                kind="class",
                variable_name=variable_name,
                metadata=ClassCleanupMetadata(
                    class_name=metadata.class_name,
                    initialized_flag=flag,
                ),
            )
            return flag
        return None

    @override
    def _emit_registered_cleanup_before_store(
        self,
        variable_name: str,
    ) -> MirVar | None:
        for entry in reversed(self._cleanup_vars):
            if entry.variable_name != variable_name:
                continue
            allocation = self._alloc_for_name(variable_name)
            if self._cleanup_owner_moved(entry.kind, allocation):
                return None
            if entry.kind != "class":
                self._emit_cleanup_entry(entry)
                return None

            metadata = required_class_cleanup_metadata(entry)
            if metadata.initialized_flag is None:
                self._emit_class_destructor(variable_name, metadata.class_name)
                return None
            self._emit_guarded_class_destructor(
                variable_name,
                metadata.class_name,
                metadata.initialized_flag,
            )
            self._store_class_cleanup_initialized_flag(
                metadata.initialized_flag,
                False,
            )
            return metadata.initialized_flag
        return None

    @override
    def _mark_cleanup_owner_reinitialized(self, variable_name: str) -> None:
        allocation = self._alloc_for_name(variable_name)
        if allocation is not None:
            allocation.reset_cleanup_ownership_transfers()

    @override
    def _store_class_cleanup_initialized_flag(
        self,
        flag: MirVar | None,
        value: bool,
    ) -> None:
        if flag is None:
            return
        current_block = required_current_block(self._current_block)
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

    @override
    def _emit_guarded_class_destructor(
        self,
        variable_name: str,
        class_name: str | None,
        initialized_flag: MirVar,
    ) -> None:
        if class_name is None:
            return
        current_function = required_current_function(self._current_func)
        current_block = required_current_block(self._current_block)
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

        self._current_block = cleanup_block
        self._emit_class_destructor(variable_name, class_name)
        cleanup_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=next_block.label),
        )
        self._current_block = next_block
