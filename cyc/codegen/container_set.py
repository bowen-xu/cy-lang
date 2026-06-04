"""LLVM lowering helpers for set runtime calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.mir.ir import MirOperand, Opcode


class SetContainerCodegenMixin:
    """Codegen helpers for heap-backed set values."""

    _SET_CONTAINER_OPS = {
        Opcode.SET_NEW,
        Opcode.SET_ADD,
        Opcode.SET_ELEM_ADDR,
        Opcode.SET_CONTAINS,
        Opcode.SET_REMOVE,
        Opcode.SET_LEN,
    }

    def _emit_set_container_instr(self, instr, meta: dict) -> bool:
        if instr.opcode not in self._SET_CONTAINER_OPS:
            return False

        if instr.opcode == Opcode.SET_NEW:
            elem_type = self._llvm_type(meta.get("elem_type"))
            create = self._llvm_module.get_global("cy_set_create")
            hash_fn, eq_fn, dtor_fn = self._hash_lifecycle_callbacks_for_type(meta.get("elem_type"))
            set_ptr = self._builder.call(create, [
                ll.Constant(self._int64, self._abi_sizeof(elem_type)),
                ll.Constant(self._int64, self._hash_key_kind(meta.get("elem_type"))),
                hash_fn,
                eq_fn,
                dtor_fn,
            ], name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, set_ptr)
            for value_var in meta.get("values", []):
                value = self._get_operand(MirOperand(kind="var", value=value_var))
                value = self._retain_value_for_container_boundary(value, meta.get("elem_type"), value_var)
                self._emit_set_add(set_ptr, value, elem_type)
            return True

        if instr.opcode == Opcode.SET_ADD:
            set_ptr = self._get_operand(instr.lhs)
            value_var = meta.get("value")
            value = self._get_operand(MirOperand(kind="var", value=value_var))
            value = self._retain_value_for_container_boundary(value, meta.get("elem_type"), value_var)
            self._emit_set_add(set_ptr, value, self._llvm_type(meta.get("elem_type")))
            return True

        if instr.opcode == Opcode.SET_ELEM_ADDR:
            set_ptr = self._get_operand(instr.lhs)
            idx = self._coerce_index_to_i64(self._get_operand(MirOperand(kind="var", value=meta.get("index"))))
            fn = self._llvm_module.get_global("cy_set_elem_ref")
            raw = self._builder.call(fn, [set_ptr, idx], name="set_elem_raw")
            elem_ptr_type = ll.PointerType(self._llvm_type(meta.get("elem_type")))
            self._bind_mir_var(instr.dest, self._builder.bitcast(raw, elem_ptr_type, name=instr.dest.name.strip("%")))
            return True

        if instr.opcode == Opcode.SET_CONTAINS:
            set_ptr = self._get_operand(instr.lhs)
            value = self._get_operand(MirOperand(kind="var", value=meta.get("value")))
            value_ptr = self._emit_temp_ptr(value, self._llvm_type(meta.get("elem_type")), "set_contains_value")
            fn = self._llvm_module.get_global("cy_set_contains")
            result = self._builder.call(fn, [set_ptr, value_ptr], name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, self._bool_from_i64(result, instr.dest.name))
            return True

        if instr.opcode == Opcode.SET_REMOVE:
            set_ptr = self._get_operand(instr.lhs)
            value = self._get_operand(MirOperand(kind="var", value=meta.get("value")))
            value_ptr = self._emit_temp_ptr(value, self._llvm_type(meta.get("elem_type")), "set_remove_value")
            fn = self._llvm_module.get_global("cy_set_remove")
            result = self._builder.call(fn, [set_ptr, value_ptr], name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, self._bool_from_i64(result, instr.dest.name))
            return True

        if instr.opcode == Opcode.SET_LEN:
            set_ptr = self._get_operand(instr.lhs)
            fn = self._llvm_module.get_global("cy_set_len")
            self._bind_mir_var(instr.dest, self._builder.call(fn, [set_ptr], name=instr.dest.name.strip("%")))
            return True

        return False

    def _emit_set_add(self, set_ptr: ll.Value, value: ll.Value, elem_type: ll.Type) -> None:
        value_ptr = self._emit_temp_ptr(value, elem_type, "set_add_value")
        fn = self._llvm_module.get_global("cy_set_add")
        self._builder.call(fn, [set_ptr, value_ptr])
