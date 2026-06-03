"""LLVM lowering helpers for dict runtime calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.mir.ir import MirOperand, Opcode


class DictContainerCodegenMixin:
    """Codegen helpers for heap-backed dict values."""

    _DICT_CONTAINER_OPS = {
        Opcode.DICT_NEW,
        Opcode.DICT_SET,
        Opcode.DICT_GET_ADDR,
        Opcode.DICT_KEY_ADDR,
        Opcode.DICT_VALUE_ADDR,
        Opcode.DICT_CONTAINS,
        Opcode.DICT_REMOVE,
        Opcode.DICT_LEN,
    }

    def _emit_dict_container_instr(self, instr, meta: dict) -> bool:
        if instr.opcode not in self._DICT_CONTAINER_OPS:
            return False

        if instr.opcode == Opcode.DICT_NEW:
            key_type = self._llvm_type(meta.get("key_type"))
            value_type = self._llvm_type(meta.get("value_type"))
            create = self._llvm_module.get_global("cy_dict_create")
            hash_fn, eq_fn, dtor_fn = self._hash_lifecycle_callbacks_for_type(meta.get("key_type"))
            dict_ptr = self._builder.call(create, [
                ll.Constant(self._int64, self._abi_sizeof(key_type)),
                ll.Constant(self._int64, self._abi_sizeof(value_type)),
                ll.Constant(self._int64, self._hash_key_kind(meta.get("key_type"))),
                hash_fn,
                eq_fn,
                dtor_fn,
            ], name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, dict_ptr)
            for key_var, value_var in meta.get("entries", []):
                key = self._get_operand(MirOperand(kind="var", value=key_var))
                value = self._get_operand(MirOperand(kind="var", value=value_var))
                key = self._retain_callable_for_container_value(key, meta.get("key_type"), key_var)
                value = self._retain_callable_for_container_value(value, meta.get("value_type"), value_var)
                self._emit_dict_set(dict_ptr, key, value, key_type, value_type)
            return True

        if instr.opcode == Opcode.DICT_SET:
            dict_ptr = self._get_operand(instr.lhs)
            key_var = meta.get("key")
            value_var = meta.get("value")
            key = self._get_operand(MirOperand(kind="var", value=key_var))
            value = self._get_operand(MirOperand(kind="var", value=value_var))
            key_type = self._llvm_type(meta.get("key_type"))
            value_type = self._llvm_type(meta.get("value_type"))
            key = self._retain_callable_for_container_value(key, meta.get("key_type"), key_var)
            value = self._retain_callable_for_container_value(value, meta.get("value_type"), value_var)
            key_ptr = self._emit_temp_ptr(key, key_type, "dict_set_key")
            self._emit_dict_value_dtor_if_present(dict_ptr, key_ptr, meta.get("value_type"), "dict_set_replace")
            self._emit_dict_set_with_key_ptr(dict_ptr, key_ptr, value, value_type)
            return True

        if instr.opcode == Opcode.DICT_GET_ADDR:
            dict_ptr = self._get_operand(instr.lhs)
            key = self._get_operand(MirOperand(kind="var", value=meta.get("key")))
            key_ptr = self._emit_temp_ptr(key, self._llvm_type(meta.get("key_type")), "dict_get_key")
            fn = self._llvm_module.get_global("cy_dict_get_ref")
            raw = self._builder.call(fn, [dict_ptr, key_ptr], name="dict_value_raw")
            value_ptr_type = ll.PointerType(self._llvm_type(meta.get("value_type")))
            self._bind_mir_var(instr.dest, self._builder.bitcast(raw, value_ptr_type, name=instr.dest.name.strip("%")))
            return True

        if instr.opcode == Opcode.DICT_KEY_ADDR:
            dict_ptr = self._get_operand(instr.lhs)
            idx = self._coerce_index_to_i64(self._get_operand(MirOperand(kind="var", value=meta.get("index"))))
            fn = self._llvm_module.get_global("cy_dict_key_ref")
            raw = self._builder.call(fn, [dict_ptr, idx], name="dict_key_raw")
            key_ptr_type = ll.PointerType(self._llvm_type(meta.get("key_type")))
            self._bind_mir_var(instr.dest, self._builder.bitcast(raw, key_ptr_type, name=instr.dest.name.strip("%")))
            return True

        if instr.opcode == Opcode.DICT_VALUE_ADDR:
            dict_ptr = self._get_operand(instr.lhs)
            idx = self._coerce_index_to_i64(self._get_operand(MirOperand(kind="var", value=meta.get("index"))))
            fn = self._llvm_module.get_global("cy_dict_value_ref")
            raw = self._builder.call(fn, [dict_ptr, idx], name="dict_value_raw")
            value_ptr_type = ll.PointerType(self._llvm_type(meta.get("value_type")))
            self._bind_mir_var(instr.dest, self._builder.bitcast(raw, value_ptr_type, name=instr.dest.name.strip("%")))
            return True

        if instr.opcode == Opcode.DICT_CONTAINS:
            dict_ptr = self._get_operand(instr.lhs)
            key = self._get_operand(MirOperand(kind="var", value=meta.get("key")))
            key_ptr = self._emit_temp_ptr(key, self._llvm_type(meta.get("key_type")), "dict_contains_key")
            fn = self._llvm_module.get_global("cy_dict_contains")
            result = self._builder.call(fn, [dict_ptr, key_ptr], name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, self._bool_from_i64(result, instr.dest.name))
            return True

        if instr.opcode == Opcode.DICT_REMOVE:
            dict_ptr = self._get_operand(instr.lhs)
            key = self._get_operand(MirOperand(kind="var", value=meta.get("key")))
            key_ptr = self._emit_temp_ptr(key, self._llvm_type(meta.get("key_type")), "dict_remove_key")
            self._emit_dict_value_dtor_if_present(dict_ptr, key_ptr, meta.get("value_type"), "dict_remove")
            fn = self._llvm_module.get_global("cy_dict_remove")
            result = self._builder.call(fn, [dict_ptr, key_ptr], name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, self._bool_from_i64(result, instr.dest.name))
            return True

        if instr.opcode == Opcode.DICT_LEN:
            dict_ptr = self._get_operand(instr.lhs)
            fn = self._llvm_module.get_global("cy_dict_len")
            self._bind_mir_var(instr.dest, self._builder.call(fn, [dict_ptr], name=instr.dest.name.strip("%")))
            return True

        return False

    def _emit_dict_set(self, dict_ptr: ll.Value, key: ll.Value, value: ll.Value, key_type: ll.Type, value_type: ll.Type) -> None:
        key_ptr = self._emit_temp_ptr(key, key_type, "dict_set_key")
        self._emit_dict_set_with_key_ptr(dict_ptr, key_ptr, value, value_type)

    def _emit_dict_set_with_key_ptr(self, dict_ptr: ll.Value, key_ptr: ll.Value, value: ll.Value, value_type: ll.Type) -> None:
        value_ptr = self._emit_temp_ptr(value, value_type, "dict_set_value")
        fn = self._llvm_module.get_global("cy_dict_set")
        self._builder.call(fn, [dict_ptr, key_ptr, value_ptr])
