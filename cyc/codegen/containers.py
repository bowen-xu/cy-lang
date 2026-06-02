"""LLVM lowering helpers for builtin container runtime calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import HirPrimitiveType, PrimitiveKind
from cyc.mir.ir import MirOperand, Opcode


class ContainerCodegenMixin:
    """Codegen helpers for list/dict/set runtime-backed values."""

    _CONTAINER_OPS = {
        Opcode.LIST_NEW,
        Opcode.LIST_APPEND,
        Opcode.LIST_GET_ADDR,
        Opcode.LIST_LEN,
        Opcode.LIST_SLICE,
        Opcode.LIST_SET_SLICE,
        Opcode.DICT_NEW,
        Opcode.DICT_SET,
        Opcode.DICT_GET_ADDR,
        Opcode.DICT_KEY_ADDR,
        Opcode.DICT_VALUE_ADDR,
        Opcode.DICT_CONTAINS,
        Opcode.DICT_REMOVE,
        Opcode.DICT_LEN,
        Opcode.SET_NEW,
        Opcode.SET_ADD,
        Opcode.SET_ELEM_ADDR,
        Opcode.SET_CONTAINS,
        Opcode.SET_REMOVE,
        Opcode.SET_LEN,
        Opcode.CONTAINER_FREE,
    }

    def _emit_container_instr(self, instr) -> bool:
        if instr.opcode not in self._CONTAINER_OPS:
            return False

        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}

        if instr.opcode == Opcode.CONTAINER_FREE:
            self._emit_container_free(instr.lhs, meta)
            return True

        if instr.opcode == Opcode.LIST_NEW:
            elem_type = meta.get("elem_type")
            llvm_elem_type = self._llvm_type(elem_type)
            create = self._llvm_module.get_global("cy_list_create")
            list_ptr = self._builder.call(create, [
                ll.Constant(self._int64, self._abi_sizeof(llvm_elem_type)),
            ], name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = list_ptr
            for value_var in meta.get("values", []):
                value = self._get_operand(MirOperand(kind='var', value=value_var))
                self._emit_list_append(list_ptr, value, llvm_elem_type)
            return True

        if instr.opcode == Opcode.LIST_APPEND:
            list_ptr = self._get_operand(instr.lhs)
            value = self._get_operand(MirOperand(kind='var', value=meta.get("value")))
            self._emit_list_append(list_ptr, value, self._llvm_type(meta.get("elem_type")))
            return True

        if instr.opcode == Opcode.LIST_GET_ADDR:
            list_ptr = self._get_operand(instr.lhs)
            idx = self._get_operand(MirOperand(kind='var', value=meta.get("index")))
            idx = self._coerce_index_to_i64(idx)
            fn = self._llvm_module.get_global("cy_list_get_ref")
            raw = self._builder.call(fn, [list_ptr, idx], name="list_elem_raw")
            elem_ptr_type = ll.PointerType(self._llvm_type(meta.get("elem_type")))
            self._var_cache[instr.dest.name] = self._builder.bitcast(raw, elem_ptr_type, name=instr.dest.name.strip('%'))
            return True

        if instr.opcode == Opcode.LIST_LEN:
            list_ptr = self._get_operand(instr.lhs)
            fn = self._llvm_module.get_global("cy_list_len")
            self._var_cache[instr.dest.name] = self._builder.call(fn, [list_ptr], name=instr.dest.name.strip('%'))
            return True

        if instr.opcode == Opcode.LIST_SLICE:
            list_ptr = self._get_operand(instr.lhs)
            args = [list_ptr]
            for key in ("start", "stop", "step"):
                args.append(self._coerce_index_to_i64(self._get_operand(MirOperand(kind='var', value=meta.get(key)))))
            args.append(ll.Constant(self._int64, 1 if meta.get("has_start") else 0))
            args.append(ll.Constant(self._int64, 1 if meta.get("has_stop") else 0))
            fn = self._llvm_module.get_global("cy_list_slice")
            self._var_cache[instr.dest.name] = self._builder.call(fn, args, name=instr.dest.name.strip('%'))
            return True

        if instr.opcode == Opcode.LIST_SET_SLICE:
            list_ptr = self._get_operand(instr.lhs)
            start = self._coerce_index_to_i64(self._get_operand(MirOperand(kind='var', value=meta.get("start"))))
            stop = self._coerce_index_to_i64(self._get_operand(MirOperand(kind='var', value=meta.get("stop"))))
            step = self._coerce_index_to_i64(self._get_operand(MirOperand(kind='var', value=meta.get("step"))))
            self._emit_list_slice_replaced_dtors(
                list_ptr,
                start,
                stop,
                step,
                bool(meta.get("has_start")),
                bool(meta.get("has_stop")),
                meta.get("elem_type"),
            )
            args = [list_ptr, start, stop, step]
            args.append(ll.Constant(self._int64, 1 if meta.get("has_start") else 0))
            args.append(ll.Constant(self._int64, 1 if meta.get("has_stop") else 0))
            replacement = self._get_operand(MirOperand(kind='var', value=meta.get("replacement")))
            if replacement.type != ll.PointerType(self._int8):
                replacement = self._builder.bitcast(replacement, ll.PointerType(self._int8), name="list_slice_repl")
            args.append(replacement)
            fn = self._llvm_module.get_global("cy_list_set_slice")
            self._builder.call(fn, args)
            return True

        if instr.opcode == Opcode.DICT_NEW:
            key_type = self._llvm_type(meta.get("key_type"))
            value_type = self._llvm_type(meta.get("value_type"))
            create = self._llvm_module.get_global("cy_dict_create")
            dict_ptr = self._builder.call(create, [
                ll.Constant(self._int64, self._abi_sizeof(key_type)),
                ll.Constant(self._int64, self._abi_sizeof(value_type)),
                ll.Constant(self._int64, self._hash_key_kind(meta.get("key_type"))),
            ], name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = dict_ptr
            for key_var, value_var in meta.get("entries", []):
                key = self._get_operand(MirOperand(kind='var', value=key_var))
                value = self._get_operand(MirOperand(kind='var', value=value_var))
                self._emit_dict_set(dict_ptr, key, value, key_type, value_type)
            return True

        if instr.opcode == Opcode.DICT_SET:
            dict_ptr = self._get_operand(instr.lhs)
            key = self._get_operand(MirOperand(kind='var', value=meta.get("key")))
            value = self._get_operand(MirOperand(kind='var', value=meta.get("value")))
            key_type = self._llvm_type(meta.get("key_type"))
            value_type = self._llvm_type(meta.get("value_type"))
            key_ptr = self._emit_temp_ptr(key, key_type, "dict_set_key")
            self._emit_dict_value_dtor_if_present(dict_ptr, key_ptr, meta.get("value_type"), "dict_set_replace")
            self._emit_dict_set_with_key_ptr(dict_ptr, key_ptr, value, value_type)
            return True

        if instr.opcode == Opcode.DICT_GET_ADDR:
            dict_ptr = self._get_operand(instr.lhs)
            key = self._get_operand(MirOperand(kind='var', value=meta.get("key")))
            key_ptr = self._emit_temp_ptr(key, self._llvm_type(meta.get("key_type")), "dict_get_key")
            fn = self._llvm_module.get_global("cy_dict_get_ref")
            raw = self._builder.call(fn, [dict_ptr, key_ptr], name="dict_value_raw")
            value_ptr_type = ll.PointerType(self._llvm_type(meta.get("value_type")))
            self._var_cache[instr.dest.name] = self._builder.bitcast(raw, value_ptr_type, name=instr.dest.name.strip('%'))
            return True

        if instr.opcode == Opcode.DICT_KEY_ADDR:
            dict_ptr = self._get_operand(instr.lhs)
            idx = self._coerce_index_to_i64(self._get_operand(MirOperand(kind='var', value=meta.get("index"))))
            fn = self._llvm_module.get_global("cy_dict_key_ref")
            raw = self._builder.call(fn, [dict_ptr, idx], name="dict_key_raw")
            key_ptr_type = ll.PointerType(self._llvm_type(meta.get("key_type")))
            self._var_cache[instr.dest.name] = self._builder.bitcast(raw, key_ptr_type, name=instr.dest.name.strip('%'))
            return True

        if instr.opcode == Opcode.DICT_VALUE_ADDR:
            dict_ptr = self._get_operand(instr.lhs)
            idx = self._coerce_index_to_i64(self._get_operand(MirOperand(kind='var', value=meta.get("index"))))
            fn = self._llvm_module.get_global("cy_dict_value_ref")
            raw = self._builder.call(fn, [dict_ptr, idx], name="dict_value_raw")
            value_ptr_type = ll.PointerType(self._llvm_type(meta.get("value_type")))
            self._var_cache[instr.dest.name] = self._builder.bitcast(raw, value_ptr_type, name=instr.dest.name.strip('%'))
            return True

        if instr.opcode == Opcode.DICT_CONTAINS:
            dict_ptr = self._get_operand(instr.lhs)
            key = self._get_operand(MirOperand(kind='var', value=meta.get("key")))
            key_ptr = self._emit_temp_ptr(key, self._llvm_type(meta.get("key_type")), "dict_contains_key")
            fn = self._llvm_module.get_global("cy_dict_contains")
            result = self._builder.call(fn, [dict_ptr, key_ptr], name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = self._bool_from_i64(result, instr.dest.name)
            return True

        if instr.opcode == Opcode.DICT_REMOVE:
            dict_ptr = self._get_operand(instr.lhs)
            key = self._get_operand(MirOperand(kind='var', value=meta.get("key")))
            key_ptr = self._emit_temp_ptr(key, self._llvm_type(meta.get("key_type")), "dict_remove_key")
            self._emit_dict_value_dtor_if_present(dict_ptr, key_ptr, meta.get("value_type"), "dict_remove")
            fn = self._llvm_module.get_global("cy_dict_remove")
            result = self._builder.call(fn, [dict_ptr, key_ptr], name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = self._bool_from_i64(result, instr.dest.name)
            return True

        if instr.opcode == Opcode.DICT_LEN:
            dict_ptr = self._get_operand(instr.lhs)
            fn = self._llvm_module.get_global("cy_dict_len")
            self._var_cache[instr.dest.name] = self._builder.call(fn, [dict_ptr], name=instr.dest.name.strip('%'))
            return True

        if instr.opcode == Opcode.SET_NEW:
            elem_type = self._llvm_type(meta.get("elem_type"))
            create = self._llvm_module.get_global("cy_set_create")
            set_ptr = self._builder.call(create, [
                ll.Constant(self._int64, self._abi_sizeof(elem_type)),
                ll.Constant(self._int64, self._hash_key_kind(meta.get("elem_type"))),
            ], name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = set_ptr
            for value_var in meta.get("values", []):
                value = self._get_operand(MirOperand(kind='var', value=value_var))
                self._emit_set_add(set_ptr, value, elem_type)
            return True

        if instr.opcode == Opcode.SET_ADD:
            set_ptr = self._get_operand(instr.lhs)
            value = self._get_operand(MirOperand(kind='var', value=meta.get("value")))
            self._emit_set_add(set_ptr, value, self._llvm_type(meta.get("elem_type")))
            return True

        if instr.opcode == Opcode.SET_ELEM_ADDR:
            set_ptr = self._get_operand(instr.lhs)
            idx = self._coerce_index_to_i64(self._get_operand(MirOperand(kind='var', value=meta.get("index"))))
            fn = self._llvm_module.get_global("cy_set_elem_ref")
            raw = self._builder.call(fn, [set_ptr, idx], name="set_elem_raw")
            elem_ptr_type = ll.PointerType(self._llvm_type(meta.get("elem_type")))
            self._var_cache[instr.dest.name] = self._builder.bitcast(raw, elem_ptr_type, name=instr.dest.name.strip('%'))
            return True

        if instr.opcode == Opcode.SET_CONTAINS:
            set_ptr = self._get_operand(instr.lhs)
            value = self._get_operand(MirOperand(kind='var', value=meta.get("value")))
            value_ptr = self._emit_temp_ptr(value, self._llvm_type(meta.get("elem_type")), "set_contains_value")
            fn = self._llvm_module.get_global("cy_set_contains")
            result = self._builder.call(fn, [set_ptr, value_ptr], name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = self._bool_from_i64(result, instr.dest.name)
            return True

        if instr.opcode == Opcode.SET_REMOVE:
            set_ptr = self._get_operand(instr.lhs)
            value = self._get_operand(MirOperand(kind='var', value=meta.get("value")))
            value_ptr = self._emit_temp_ptr(value, self._llvm_type(meta.get("elem_type")), "set_remove_value")
            fn = self._llvm_module.get_global("cy_set_remove")
            result = self._builder.call(fn, [set_ptr, value_ptr], name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = self._bool_from_i64(result, instr.dest.name)
            return True

        if instr.opcode == Opcode.SET_LEN:
            set_ptr = self._get_operand(instr.lhs)
            fn = self._llvm_module.get_global("cy_set_len")
            self._var_cache[instr.dest.name] = self._builder.call(fn, [set_ptr], name=instr.dest.name.strip('%'))
            return True

        return False

    def _emit_list_append(self, list_ptr: ll.Value, value: ll.Value, elem_type: ll.Type) -> None:
        erased = self._emit_temp_ptr(value, elem_type, "list_append_elem")
        fn = self._llvm_module.get_global("cy_list_append")
        self._builder.call(fn, [list_ptr, erased])

    def _emit_temp_ptr(self, value: ll.Value, target_type: ll.Type, name: str) -> ll.Value:
        if hasattr(value.type, "pointee") and str(value.type.pointee) == str(target_type):
            value = self._builder.load(value, name=name + "_value")
        if value.type != target_type:
            value = self._coerce_value_to_type(value, target_type)
        slot = self._builder.alloca(target_type, name=name + "_tmp")
        self._builder.store(value, slot)
        return self._builder.bitcast(slot, ll.PointerType(self._int8), name=name)

    def _emit_dict_set(self, dict_ptr: ll.Value, key: ll.Value, value: ll.Value, key_type: ll.Type, value_type: ll.Type) -> None:
        key_ptr = self._emit_temp_ptr(key, key_type, "dict_set_key")
        self._emit_dict_set_with_key_ptr(dict_ptr, key_ptr, value, value_type)

    def _emit_dict_set_with_key_ptr(self, dict_ptr: ll.Value, key_ptr: ll.Value, value: ll.Value, value_type: ll.Type) -> None:
        value_ptr = self._emit_temp_ptr(value, value_type, "dict_set_value")
        fn = self._llvm_module.get_global("cy_dict_set")
        self._builder.call(fn, [dict_ptr, key_ptr, value_ptr])

    def _emit_set_add(self, set_ptr: ll.Value, value: ll.Value, elem_type: ll.Type) -> None:
        value_ptr = self._emit_temp_ptr(value, elem_type, "set_add_value")
        fn = self._llvm_module.get_global("cy_set_add")
        self._builder.call(fn, [set_ptr, value_ptr])

    def _coerce_index_to_i64(self, value: ll.Value) -> ll.Value:
        if isinstance(value.type, ll.IntType) and value.type.width != self._int64.width:
            return self._coerce_value_to_type(value, self._int64)
        return value

    def _bool_from_i64(self, value: ll.Value, name: str) -> ll.Value:
        return self._builder.icmp_unsigned("!=", value, ll.Constant(self._int64, 0), name=name.strip('%') + "_bool")

    def _hash_key_kind(self, hir_type) -> int:
        if isinstance(hir_type, HirPrimitiveType) and hir_type.kind == PrimitiveKind.STR:
            return 1
        return 0
