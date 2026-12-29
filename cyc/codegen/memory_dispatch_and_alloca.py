"""Dispatch memory MIR opcodes and emit slice and stack allocations."""

from __future__ import annotations

from typing import Final, cast

from cyc.codegen.memory_contracts import (
    required_dest,
    slice_constructor_metadata,
)
from cyc.codegen.memory_host import MemoryCodegenMixinBase
from cyc.hir.nodes import HirType
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["MemoryCodegenDispatchAndAllocaMixin"]


_MEMORY_OPS: Final[frozenset[Opcode]] = frozenset(
    {
        Opcode.ALLOCA,
        Opcode.STORE,
        Opcode.LOAD,
        Opcode.PTR_ADD,
        Opcode.PTR_DIFF,
        Opcode.RAW_ALLOC,
        Opcode.RAW_DEALLOC,
        Opcode.GEP,
        Opcode.SLICE_NEW,
        Opcode.CLASS_BASE_ADDR,
    }
)


class MemoryCodegenDispatchAndAllocaMixin:
    """Handle memory opcode dispatch, slice value, and stack slot construction."""

    def _emit_memory_instr(
        self: MemoryCodegenMixinBase,
        instruction: MirInstr,
    ) -> bool:
        if instruction.opcode not in _MEMORY_OPS:
            return False
        if instruction.opcode == Opcode.ALLOCA:
            self._emit_alloca(instruction)
        elif instruction.opcode == Opcode.STORE:
            self._emit_store(instruction)
        elif instruction.opcode == Opcode.LOAD:
            self._emit_load(instruction)
        elif instruction.opcode == Opcode.PTR_ADD:
            self._emit_ptr_add(instruction)
        elif instruction.opcode == Opcode.PTR_DIFF:
            self._emit_ptr_diff(instruction)
        elif instruction.opcode == Opcode.RAW_ALLOC:
            self._emit_raw_alloc(instruction)
        elif instruction.opcode == Opcode.RAW_DEALLOC:
            self._emit_raw_dealloc(instruction)
        elif instruction.opcode == Opcode.GEP:
            self._emit_gep(instruction)
        elif instruction.opcode == Opcode.SLICE_NEW:
            self._emit_slice_new(instruction)
        elif instruction.opcode == Opcode.CLASS_BASE_ADDR:
            self._emit_class_base_addr(instruction)
        return True

    def _emit_slice_new(
        self: MemoryCodegenMixinBase,
        instruction: MirInstr,
    ) -> None:
        destination = required_dest(instruction)
        metadata = slice_constructor_metadata(instruction.rhs)
        slice_type = self._llvm_type(cast(HirType | None, destination.type))
        value = self._null(slice_type)
        for index, key in enumerate(("start", "stop", "step")):
            part = cast(object, metadata.get(key))
            part = part if isinstance(part, MirVar) else None
            if part is None:
                field = self._const_i64(0)
            else:
                field = self._get_operand(MirOperand(kind="var", value=part))
                field = self._coerce_value_to_type(field, self._int64)
            value = self._insert_value(
                value,
                field,
                index,
                name=f"{destination.name.strip('%')}_{key}",
            )
        for index, key in enumerate(
            ("has_start", "has_stop", "has_step"),
            start=3,
        ):
            field = self._const_i1(bool(metadata.get(key)))
            value = self._insert_value(
                value,
                field,
                index,
                name=f"{destination.name.strip('%')}_{key}",
            )
        _ = self._bind_mir_var(destination, value)

    def _emit_alloca(
        self: MemoryCodegenMixinBase,
        instruction: MirInstr,
    ) -> None:
        destination = required_dest(instruction)
        variable_name = destination.name.strip("%")
        allocation_type = self._int64
        if destination.type_hint:
            class_type = self._class_types.get(destination.type_hint)
            if class_type is not None:
                allocation_type = class_type
        destination_hir_type = cast(HirType | None, destination.type)
        if destination.type_hint is None and destination_hir_type is not None:
            allocation_type = self._llvm_type_for_mir_var(destination)
            if self._is_void_type(allocation_type):
                allocation_type = self._llvm_param_type(destination_hir_type)
        result = self._alloca(allocation_type, name=variable_name)
        self._mark_known_nonnull_address(result)
        _ = self._bind_mir_var(destination, result)
        self._mark_unsigned(
            result,
            destination_hir_type,
        )
