"""LLVM lowering helpers for set runtime calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import HirFuncType, HirSetType
from cyc.mir.ir import MirOperand, Opcode


class SetContainerCodegenMixin:
    """Codegen helpers for heap-backed set values."""

    _SET_CONTAINER_OPS = {
        Opcode.SET_NEW,
        Opcode.SET_COPY,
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
            elem_callable_clean = meta.get("elem_callable_abi") == "clean"
            elem_type = self._llvm_set_elem_type(meta.get("elem_type"), clean_callable=elem_callable_clean)
            create = self._llvm_module.get_global("cy_set_create")
            hash_fn, eq_fn, dtor_fn = self._hash_lifecycle_callbacks_for_type(
                meta.get("elem_type"),
                callable_abi=meta.get("elem_callable_abi"),
            )
            set_ptr = self._builder.call(create, [
                ll.Constant(self._int64, self._abi_sizeof(elem_type)),
                ll.Constant(self._int64, self._hash_key_kind(meta.get("elem_type"))),
                hash_fn,
                eq_fn,
                dtor_fn,
            ], name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, set_ptr)
            instr.dest._set_owned = True
            instr.dest.set_elem_callable_abi = meta.get("elem_callable_abi")
            for value_var in meta.get("values", []):
                value = self._get_operand(MirOperand(kind="var", value=value_var))
                value = self._retain_value_for_container_boundary(
                    value,
                    meta.get("elem_type"),
                    value_var,
                    clean_callable=elem_callable_clean,
                )
                self._emit_set_add(set_ptr, value, elem_type)
            return True

        if instr.opcode == Opcode.SET_COPY:
            source = self._get_operand(instr.lhs)
            set_type = meta.get("type")
            copied = self._emit_set_copy_value(
                source,
                set_type,
                "set_copy",
                elem_callable_abi=meta.get("elem_callable_abi"),
            )
            self._bind_mir_var(instr.dest, copied)
            instr.dest._set_owned = True
            instr.dest.set_elem_callable_abi = meta.get("elem_callable_abi")
            return True

        if instr.opcode == Opcode.SET_ADD:
            set_ptr = self._get_operand(instr.lhs)
            value_var = meta.get("value")
            value = self._get_operand(MirOperand(kind="var", value=value_var))
            elem_callable_clean = meta.get("elem_callable_abi") == "clean"
            value = self._retain_value_for_container_boundary(
                value,
                meta.get("elem_type"),
                value_var,
                clean_callable=elem_callable_clean,
            )
            self._emit_set_add(
                set_ptr,
                value,
                self._llvm_set_elem_type(meta.get("elem_type"), clean_callable=elem_callable_clean),
            )
            return True

        if instr.opcode == Opcode.SET_ELEM_ADDR:
            set_ptr = self._get_operand(instr.lhs)
            idx = self._coerce_index_to_i64(self._get_operand(MirOperand(kind="var", value=meta.get("index"))))
            fn = self._llvm_module.get_global("cy_set_elem_ref")
            raw = self._builder.call(fn, [set_ptr, idx], name="set_elem_raw")
            elem_ptr_type = ll.PointerType(
                self._llvm_set_elem_type(
                    meta.get("elem_type"),
                    clean_callable=meta.get("elem_callable_abi") == "clean",
                )
            )
            instr.dest.callable_abi = meta.get("elem_callable_abi")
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

    def _llvm_set_elem_type(self, hir_type, *, clean_callable: bool = False) -> ll.Type:
        if isinstance(hir_type, HirFuncType) and clean_callable:
            return self._llvm_callable_type_for_abi(hir_type, clean=True)
        return self._llvm_type(hir_type)

    def _emit_set_add(self, set_ptr: ll.Value, value: ll.Value, elem_type: ll.Type) -> None:
        value_ptr = self._emit_temp_ptr(value, elem_type, "set_add_value")
        fn = self._llvm_module.get_global("cy_set_add")
        self._builder.call(fn, [set_ptr, value_ptr])

    def _retain_set_for_value_boundary(self, set_ptr: ll.Value, set_type: HirSetType, source_var=None) -> ll.Value:
        if bool(getattr(source_var, "_set_owned", False)):
            source_var._set_moved = True
            return set_ptr
        return self._emit_set_copy_value(
            set_ptr,
            set_type,
            "set_retain",
            elem_callable_abi=getattr(source_var, "set_elem_callable_abi", None),
        )

    def _emit_set_copy_value(
        self,
        set_ptr: ll.Value,
        set_type: HirSetType,
        name: str,
        *,
        elem_callable_abi: str | None = None,
    ) -> ll.Value:
        elem_callable_clean = elem_callable_abi == "clean"
        elem_type = self._llvm_set_elem_type(set_type.inner, clean_callable=elem_callable_clean)
        create = self._llvm_module.get_global("cy_set_create")
        hash_fn, eq_fn, dtor_fn = self._hash_lifecycle_callbacks_for_type(
            set_type.inner,
            callable_abi=elem_callable_abi,
        )
        copied = self._builder.call(create, [
            ll.Constant(self._int64, self._abi_sizeof(elem_type)),
            ll.Constant(self._int64, self._hash_key_kind(set_type.inner)),
            hash_fn,
            eq_fn,
            dtor_fn,
        ], name=name)
        length = self._builder.call(self._llvm_module.get_global("cy_set_len"), [set_ptr], name=f"{name}_len")
        idx_slot = self._builder.alloca(self._int64, name=f"{name}_idx")
        self._builder.store(ll.Constant(self._int64, 0), idx_slot)

        current_func = self._builder.function
        cond_block = current_func.append_basic_block(f"{name}_cond")
        body_block = current_func.append_basic_block(f"{name}_body")
        done_block = current_func.append_basic_block(f"{name}_done")
        self._builder.branch(cond_block)

        self._builder.position_at_end(cond_block)
        idx = self._builder.load(idx_slot, name=f"{name}_idx_value")
        has_next = self._builder.icmp_unsigned("<", idx, length, name=f"{name}_has_next")
        self._builder.cbranch(has_next, body_block, done_block)

        self._builder.position_at_end(body_block)
        raw = self._builder.call(self._llvm_module.get_global("cy_set_elem_ref"), [set_ptr, idx], name=f"{name}_elem_raw")
        elem_ptr = self._builder.bitcast(raw, ll.PointerType(elem_type), name=f"{name}_elem")
        value = self._builder.load(elem_ptr, name=f"{name}_value")
        value = self._retain_value_for_container_boundary(
            value,
            set_type.inner,
            clean_callable=elem_callable_clean,
        )
        self._emit_set_add(copied, value, elem_type)
        next_idx = self._builder.add(idx, ll.Constant(self._int64, 1), name=f"{name}_next_idx")
        self._builder.store(next_idx, idx_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)
        return copied
