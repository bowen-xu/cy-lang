"""Memory codegen 的 dispatch_and_alloca 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.memory import (
    MirOperand,
    Opcode,
)


class _MemoryCodegenDispatchAndAlloca:
    """封装 memory codegen 的 dispatch_and_alloca 阶段。"""

    def _emit_memory_instr(self, instr) -> bool:
        if instr.opcode not in self._MEMORY_OPS:
            return False
        if instr.opcode == Opcode.ALLOCA:
            self._emit_alloca(instr)
        elif instr.opcode == Opcode.STORE:
            self._emit_store(instr)
        elif instr.opcode == Opcode.LOAD:
            self._emit_load(instr)
        elif instr.opcode == Opcode.PTR_ADD:
            self._emit_ptr_add(instr)
        elif instr.opcode == Opcode.PTR_DIFF:
            self._emit_ptr_diff(instr)
        elif instr.opcode == Opcode.RAW_ALLOC:
            self._emit_raw_alloc(instr)
        elif instr.opcode == Opcode.RAW_DEALLOC:
            self._emit_raw_dealloc(instr)
        elif instr.opcode == Opcode.GEP:
            self._emit_gep(instr)
        elif instr.opcode == Opcode.SLICE_NEW:
            self._emit_slice_new(instr)
        elif instr.opcode == Opcode.CLASS_BASE_ADDR:
            self._emit_class_base_addr(instr)
        return True

    def _emit_slice_new(self, instr) -> None:
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        slice_type = self._llvm_type(instr.dest.type)
        value = self._null(slice_type)
        for index, key in enumerate(("start", "stop", "step")):
            part = meta.get(key)
            if part is None:
                field = self._const_i64(0)
            else:
                field = self._get_operand(MirOperand(kind="var", value=part))
                field = self._coerce_value_to_type(field, self._int64)
            value = self._insert_value(value, field, index, name=f"{instr.dest.name.strip('%')}_{key}")
        for index, key in enumerate(("has_start", "has_stop", "has_step"), start=3):
            field = self._const_i1(bool(meta.get(key)))
            value = self._insert_value(value, field, index, name=f"{instr.dest.name.strip('%')}_{key}")
        self._bind_mir_var(instr.dest, value)

    def _emit_alloca(self, instr) -> None:
        var_name = instr.dest.name.strip("%")
        alloc_type = self._int64
        if hasattr(instr.dest, "type_hint") and instr.dest.type_hint:
            cls_name = instr.dest.type_hint
            if cls_name in self._class_types:
                alloc_type = self._class_types[cls_name]
        elif instr.dest.type is not None:
            alloc_type = self._llvm_type_for_mir_var(instr.dest)
            if self._is_void_type(alloc_type):
                alloc_type = self._llvm_param_type(instr.dest.type)
        result = self._alloca(alloc_type, name=var_name)
        self._bind_mir_var(instr.dest, result)
        self._mark_unsigned(result, instr.dest.type)
