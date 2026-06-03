"""LLVM lowering helpers for list runtime calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import HirFuncType
from cyc.mir.ir import MirOperand, Opcode


class ListContainerCodegenMixin:
    """Codegen helpers for heap-backed list values."""

    _LIST_CONTAINER_OPS = {
        Opcode.LIST_NEW,
        Opcode.LIST_APPEND,
        Opcode.LIST_GET_ADDR,
        Opcode.LIST_LEN,
        Opcode.LIST_SLICE,
        Opcode.LIST_SET_SLICE,
    }

    def _emit_list_container_instr(self, instr, meta: dict) -> bool:
        if instr.opcode not in self._LIST_CONTAINER_OPS:
            return False

        if instr.opcode == Opcode.LIST_NEW:
            elem_type = meta.get("elem_type")
            llvm_elem_type = self._llvm_type(elem_type)
            create = self._llvm_module.get_global("cy_list_create")
            list_ptr = self._builder.call(create, [
                ll.Constant(self._int64, self._abi_sizeof(llvm_elem_type)),
            ], name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, list_ptr)
            for value_var in meta.get("values", []):
                value = self._get_operand(MirOperand(kind="var", value=value_var))
                value = self._retain_callable_for_container_value(value, elem_type, value_var)
                self._emit_list_append(list_ptr, value, llvm_elem_type)
            return True

        if instr.opcode == Opcode.LIST_APPEND:
            list_ptr = self._get_operand(instr.lhs)
            value_var = meta.get("value")
            value = self._get_operand(MirOperand(kind="var", value=value_var))
            elem_type = meta.get("elem_type")
            value = self._retain_callable_for_container_value(value, elem_type, value_var)
            self._emit_list_append(list_ptr, value, self._llvm_type(elem_type))
            return True

        if instr.opcode == Opcode.LIST_GET_ADDR:
            list_ptr = self._get_operand(instr.lhs)
            idx = self._coerce_index_to_i64(self._get_operand(MirOperand(kind="var", value=meta.get("index"))))
            fn = self._llvm_module.get_global("cy_list_get_ref")
            raw = self._builder.call(fn, [list_ptr, idx], name="list_elem_raw")
            elem_ptr_type = ll.PointerType(self._llvm_type(meta.get("elem_type")))
            self._bind_mir_var(instr.dest, self._builder.bitcast(raw, elem_ptr_type, name=instr.dest.name.strip("%")))
            return True

        if instr.opcode == Opcode.LIST_LEN:
            list_ptr = self._get_operand(instr.lhs)
            fn = self._llvm_module.get_global("cy_list_len")
            self._bind_mir_var(instr.dest, self._builder.call(fn, [list_ptr], name=instr.dest.name.strip("%")))
            return True

        if instr.opcode == Opcode.LIST_SLICE:
            list_ptr = self._get_operand(instr.lhs)
            args = [list_ptr]
            for key in ("start", "stop", "step"):
                args.append(self._coerce_index_to_i64(self._get_operand(MirOperand(kind="var", value=meta.get(key)))))
            args.append(ll.Constant(self._int64, 1 if meta.get("has_start") else 0))
            args.append(ll.Constant(self._int64, 1 if meta.get("has_stop") else 0))
            fn = self._llvm_module.get_global("cy_list_slice")
            self._bind_mir_var(instr.dest, self._builder.call(fn, args, name=instr.dest.name.strip("%")))
            return True

        if instr.opcode == Opcode.LIST_SET_SLICE:
            list_ptr = self._get_operand(instr.lhs)
            start = self._coerce_index_to_i64(self._get_operand(MirOperand(kind="var", value=meta.get("start"))))
            stop = self._coerce_index_to_i64(self._get_operand(MirOperand(kind="var", value=meta.get("stop"))))
            step = self._coerce_index_to_i64(self._get_operand(MirOperand(kind="var", value=meta.get("step"))))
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
            replacement = self._get_operand(MirOperand(kind="var", value=meta.get("replacement")))
            if replacement.type != ll.PointerType(self._int8):
                replacement = self._builder.bitcast(replacement, ll.PointerType(self._int8), name="list_slice_repl")
            args.append(replacement)
            fn = self._llvm_module.get_global("cy_list_set_slice")
            self._builder.call(fn, args)
            return True

        return False

    def _emit_list_append(self, list_ptr: ll.Value, value: ll.Value, elem_type: ll.Type) -> None:
        erased = self._emit_temp_ptr(value, elem_type, "list_append_elem")
        fn = self._llvm_module.get_global("cy_list_append")
        self._builder.call(fn, [list_ptr, erased])

    def _retain_callable_for_container_value(self, value: ll.Value, hir_type, source_var=None) -> ll.Value:
        if not isinstance(hir_type, HirFuncType):
            return value
        if bool(getattr(source_var, "_callable_env_owned", False)):
            source_var._callable_env_moved = True
            return value
        return self._emit_callable_copy_value(value, hir_type)
