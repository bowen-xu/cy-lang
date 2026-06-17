"""LLVM lowering helpers for dict runtime calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import HirDictType, HirFuncType, HirListType, HirTupleType
from cyc.mir.ir import MirOperand, Opcode


class DictContainerCodegenMixin:
    """Codegen helpers for heap-backed dict values."""

    _DICT_CONTAINER_OPS = {
        Opcode.DICT_NEW,
        Opcode.DICT_COPY,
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
            value_callable_clean = meta.get("value_callable_abi") == "clean"
            value_list_elem_callable_abi = meta.get("value_list_elem_callable_abi")
            value_tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
            value_tuple_elem_list_elem_callable_abis = meta.get("value_tuple_elem_list_elem_callable_abis")
            value_tuple_elem_tuple_elem_callable_abis = meta.get("value_tuple_elem_tuple_elem_callable_abis")
            value_tuple_elem_dict_value_callable_abis = meta.get("value_tuple_elem_dict_value_callable_abis")
            value_type = self._llvm_dict_value_type(
                meta.get("value_type"),
                clean_callable=value_callable_clean,
                tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
            )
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
            instr.dest._dict_owned = True
            for key_var, value_var in meta.get("entries", []):
                key = self._get_operand(MirOperand(kind="var", value=key_var))
                value = self._get_operand(MirOperand(kind="var", value=value_var))
                key = self._retain_value_for_container_boundary(key, meta.get("key_type"), key_var)
                value = self._retain_value_for_container_boundary(
                    value,
                    meta.get("value_type"),
                    value_var,
                    clean_callable=value_callable_clean,
                    list_elem_callable_abi=value_list_elem_callable_abi,
                    tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                    tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
                    tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
                    tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
                )
                self._emit_dict_set(dict_ptr, key, value, key_type, value_type)
            instr.dest.dict_value_callable_abi = meta.get("value_callable_abi")
            instr.dest.dict_value_list_elem_callable_abi = meta.get("value_list_elem_callable_abi")
            instr.dest.dict_value_tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
            instr.dest.dict_value_tuple_elem_list_elem_callable_abis = value_tuple_elem_list_elem_callable_abis
            instr.dest.dict_value_tuple_elem_tuple_elem_callable_abis = value_tuple_elem_tuple_elem_callable_abis
            instr.dest.dict_value_tuple_elem_dict_value_callable_abis = value_tuple_elem_dict_value_callable_abis
            return True

        if instr.opcode == Opcode.DICT_COPY:
            source = self._get_operand(instr.lhs)
            dict_type = meta.get("type")
            copied = self._emit_dict_copy_value(
                source,
                dict_type,
                "dict_copy",
                value_callable_abi=meta.get("value_callable_abi"),
                value_list_elem_callable_abi=meta.get("value_list_elem_callable_abi"),
                value_tuple_elem_callable_abis=meta.get("value_tuple_elem_callable_abis"),
                value_tuple_elem_list_elem_callable_abis=meta.get("value_tuple_elem_list_elem_callable_abis"),
                value_tuple_elem_tuple_elem_callable_abis=meta.get("value_tuple_elem_tuple_elem_callable_abis"),
                value_tuple_elem_dict_value_callable_abis=meta.get("value_tuple_elem_dict_value_callable_abis"),
            )
            self._bind_mir_var(instr.dest, copied)
            instr.dest._dict_owned = True
            instr.dest.dict_value_callable_abi = meta.get("value_callable_abi")
            instr.dest.dict_value_list_elem_callable_abi = meta.get("value_list_elem_callable_abi")
            instr.dest.dict_value_tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
            instr.dest.dict_value_tuple_elem_list_elem_callable_abis = meta.get("value_tuple_elem_list_elem_callable_abis")
            instr.dest.dict_value_tuple_elem_tuple_elem_callable_abis = meta.get("value_tuple_elem_tuple_elem_callable_abis")
            instr.dest.dict_value_tuple_elem_dict_value_callable_abis = meta.get("value_tuple_elem_dict_value_callable_abis")
            return True

        if instr.opcode == Opcode.DICT_SET:
            dict_ptr = self._get_operand(instr.lhs)
            key_var = meta.get("key")
            value_var = meta.get("value")
            key = self._get_operand(MirOperand(kind="var", value=key_var))
            value = self._get_operand(MirOperand(kind="var", value=value_var))
            key_type = self._llvm_type(meta.get("key_type"))
            value_callable_clean = meta.get("value_callable_abi") == "clean"
            value_list_elem_callable_abi = meta.get("value_list_elem_callable_abi")
            value_tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
            value_tuple_elem_list_elem_callable_abis = meta.get("value_tuple_elem_list_elem_callable_abis")
            value_tuple_elem_tuple_elem_callable_abis = meta.get("value_tuple_elem_tuple_elem_callable_abis")
            value_tuple_elem_dict_value_callable_abis = meta.get("value_tuple_elem_dict_value_callable_abis")
            value_type = self._llvm_dict_value_type(
                meta.get("value_type"),
                clean_callable=value_callable_clean,
                tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
            )
            key = self._retain_value_for_container_boundary(key, meta.get("key_type"), key_var)
            value = self._retain_value_for_container_boundary(
                value,
                meta.get("value_type"),
                value_var,
                clean_callable=value_callable_clean,
                list_elem_callable_abi=value_list_elem_callable_abi,
                tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
            )
            key_ptr = self._emit_temp_ptr(key, key_type, "dict_set_key")
            self._emit_dict_value_dtor_if_present(
                dict_ptr,
                key_ptr,
                meta.get("value_type"),
                "dict_set_replace",
                value_callable_abi=meta.get("value_callable_abi"),
                value_list_elem_callable_abi=meta.get("value_list_elem_callable_abi"),
                value_tuple_elem_callable_abis=meta.get("value_tuple_elem_callable_abis"),
                value_tuple_elem_list_elem_callable_abis=meta.get("value_tuple_elem_list_elem_callable_abis"),
                value_tuple_elem_tuple_elem_callable_abis=meta.get("value_tuple_elem_tuple_elem_callable_abis"),
                value_tuple_elem_dict_value_callable_abis=meta.get("value_tuple_elem_dict_value_callable_abis"),
            )
            self._emit_dict_set_with_key_ptr(dict_ptr, key_ptr, value, value_type)
            return True

        if instr.opcode == Opcode.DICT_GET_ADDR:
            dict_ptr = self._get_operand(instr.lhs)
            key = self._get_operand(MirOperand(kind="var", value=meta.get("key")))
            key_ptr = self._emit_temp_ptr(key, self._llvm_type(meta.get("key_type")), "dict_get_key")
            fn = self._llvm_module.get_global("cy_dict_get_ref")
            raw = self._builder.call(fn, [dict_ptr, key_ptr], name="dict_value_raw")
            value_ptr_type = ll.PointerType(
                self._llvm_dict_value_type(
                    meta.get("value_type"),
                    clean_callable=meta.get("value_callable_abi") == "clean",
                    tuple_elem_callable_abis=meta.get("value_tuple_elem_callable_abis"),
                    tuple_elem_tuple_elem_callable_abis=meta.get("value_tuple_elem_tuple_elem_callable_abis"),
                )
            )
            instr.dest.callable_abi = meta.get("value_callable_abi")
            value_type = meta.get("value_type")
            value_list_elem_callable_abi = meta.get("value_list_elem_callable_abi")
            if isinstance(value_type, HirListType):
                if isinstance(value_type.inner, HirFuncType):
                    instr.dest.list_elem_callable_abi = value_list_elem_callable_abi
                elif isinstance(value_type.inner, HirListType):
                    instr.dest.list_elem_list_elem_callable_abi = value_list_elem_callable_abi
                elif isinstance(value_type.inner, HirDictType):
                    inner_value = value_type.inner.value
                    instr.dest.list_elem_dict_value_callable_abi = (
                        value_list_elem_callable_abi if isinstance(inner_value, HirFuncType) else None
                    )
                    instr.dest.list_elem_dict_value_list_elem_callable_abi = (
                        value_list_elem_callable_abi if isinstance(inner_value, (HirListType, HirDictType)) else None
                    )
                    instr.dest.list_elem_dict_value_tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
            elif isinstance(value_type, HirDictType):
                instr.dest.dict_value_callable_abi = meta.get("value_callable_abi")
                instr.dest.dict_value_list_elem_callable_abi = value_list_elem_callable_abi
                instr.dest.dict_value_tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
                instr.dest.dict_value_tuple_elem_list_elem_callable_abis = meta.get("value_tuple_elem_list_elem_callable_abis")
                instr.dest.dict_value_tuple_elem_tuple_elem_callable_abis = meta.get("value_tuple_elem_tuple_elem_callable_abis")
                instr.dest.dict_value_tuple_elem_dict_value_callable_abis = meta.get("value_tuple_elem_dict_value_callable_abis")
            instr.dest.tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
            instr.dest.tuple_elem_list_elem_callable_abis = meta.get("value_tuple_elem_list_elem_callable_abis")
            instr.dest.tuple_elem_tuple_elem_callable_abis = meta.get("value_tuple_elem_tuple_elem_callable_abis")
            instr.dest.tuple_elem_dict_value_callable_abis = meta.get("value_tuple_elem_dict_value_callable_abis")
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
            value_ptr_type = ll.PointerType(
                self._llvm_dict_value_type(
                    meta.get("value_type"),
                    clean_callable=meta.get("value_callable_abi") == "clean",
                    tuple_elem_callable_abis=meta.get("value_tuple_elem_callable_abis"),
                    tuple_elem_tuple_elem_callable_abis=meta.get("value_tuple_elem_tuple_elem_callable_abis"),
                )
            )
            instr.dest.callable_abi = meta.get("value_callable_abi")
            value_type = meta.get("value_type")
            value_list_elem_callable_abi = meta.get("value_list_elem_callable_abi")
            if isinstance(value_type, HirListType):
                if isinstance(value_type.inner, HirFuncType):
                    instr.dest.list_elem_callable_abi = value_list_elem_callable_abi
                elif isinstance(value_type.inner, HirListType):
                    instr.dest.list_elem_list_elem_callable_abi = value_list_elem_callable_abi
                elif isinstance(value_type.inner, HirDictType):
                    inner_value = value_type.inner.value
                    instr.dest.list_elem_dict_value_callable_abi = (
                        value_list_elem_callable_abi if isinstance(inner_value, HirFuncType) else None
                    )
                    instr.dest.list_elem_dict_value_list_elem_callable_abi = (
                        value_list_elem_callable_abi if isinstance(inner_value, (HirListType, HirDictType)) else None
                    )
                    instr.dest.list_elem_dict_value_tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
            elif isinstance(value_type, HirDictType):
                instr.dest.dict_value_callable_abi = meta.get("value_callable_abi")
                instr.dest.dict_value_list_elem_callable_abi = value_list_elem_callable_abi
                instr.dest.dict_value_tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
                instr.dest.dict_value_tuple_elem_list_elem_callable_abis = meta.get("value_tuple_elem_list_elem_callable_abis")
                instr.dest.dict_value_tuple_elem_tuple_elem_callable_abis = meta.get("value_tuple_elem_tuple_elem_callable_abis")
                instr.dest.dict_value_tuple_elem_dict_value_callable_abis = meta.get("value_tuple_elem_dict_value_callable_abis")
            instr.dest.tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
            instr.dest.tuple_elem_list_elem_callable_abis = meta.get("value_tuple_elem_list_elem_callable_abis")
            instr.dest.tuple_elem_tuple_elem_callable_abis = meta.get("value_tuple_elem_tuple_elem_callable_abis")
            instr.dest.tuple_elem_dict_value_callable_abis = meta.get("value_tuple_elem_dict_value_callable_abis")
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
            self._emit_dict_value_dtor_if_present(
                dict_ptr,
                key_ptr,
                meta.get("value_type"),
                "dict_remove",
                value_callable_abi=meta.get("value_callable_abi"),
                value_list_elem_callable_abi=meta.get("value_list_elem_callable_abi"),
                value_tuple_elem_callable_abis=meta.get("value_tuple_elem_callable_abis"),
                value_tuple_elem_dict_value_callable_abis=meta.get("value_tuple_elem_dict_value_callable_abis"),
            )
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

    def _llvm_dict_value_type(
        self,
        hir_type,
        *,
        clean_callable: bool = False,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
    ) -> ll.Type:
        if clean_callable and isinstance(hir_type, HirFuncType):
            return self._llvm_clean_callable_type(hir_type)
        if isinstance(hir_type, HirTupleType) and (
            tuple_elem_callable_abis is not None or tuple_elem_tuple_elem_callable_abis is not None
        ):
            return self._llvm_tuple_type_for_abi(
                hir_type,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            )
        return self._llvm_type(hir_type)

    def _retain_dict_for_value_boundary(
        self,
        dict_ptr: ll.Value,
        dict_type: HirDictType,
        source_var=None,
        *,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ll.Value:
        if bool(getattr(source_var, "_dict_owned", False)):
            source_var._dict_moved = True
            return dict_ptr
        return self._emit_dict_copy_value(
            dict_ptr,
            dict_type,
            "dict_retain",
            value_callable_abi=value_callable_abi or getattr(source_var, "dict_value_callable_abi", None),
            value_list_elem_callable_abi=(
                value_list_elem_callable_abi
                or getattr(source_var, "dict_value_list_elem_callable_abi", None)
            ),
            value_tuple_elem_callable_abis=(
                value_tuple_elem_callable_abis
                or getattr(source_var, "dict_value_tuple_elem_callable_abis", None)
            ),
            value_tuple_elem_list_elem_callable_abis=(
                value_tuple_elem_list_elem_callable_abis
                or getattr(source_var, "dict_value_tuple_elem_list_elem_callable_abis", None)
            ),
            value_tuple_elem_tuple_elem_callable_abis=(
                value_tuple_elem_tuple_elem_callable_abis
                or getattr(source_var, "dict_value_tuple_elem_tuple_elem_callable_abis", None)
            ),
            value_tuple_elem_dict_value_callable_abis=(
                value_tuple_elem_dict_value_callable_abis
                or getattr(source_var, "dict_value_tuple_elem_dict_value_callable_abis", None)
            ),
        )

    def _emit_dict_copy_value(
        self,
        dict_ptr: ll.Value,
        dict_type: HirDictType,
        name: str,
        *,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ll.Value:
        key_type = self._llvm_type(dict_type.key)
        value_callable_clean = value_callable_abi == "clean"
        value_type = self._llvm_dict_value_type(
            dict_type.value,
            clean_callable=value_callable_clean,
            tuple_elem_callable_abis=value_tuple_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
        )
        create = self._llvm_module.get_global("cy_dict_create")
        hash_fn, eq_fn, dtor_fn = self._hash_lifecycle_callbacks_for_type(dict_type.key)
        copied = self._builder.call(create, [
            ll.Constant(self._int64, self._abi_sizeof(key_type)),
            ll.Constant(self._int64, self._abi_sizeof(value_type)),
            ll.Constant(self._int64, self._hash_key_kind(dict_type.key)),
            hash_fn,
            eq_fn,
            dtor_fn,
        ], name=name)
        length = self._builder.call(self._llvm_module.get_global("cy_dict_len"), [dict_ptr], name=f"{name}_len")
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
        key_raw = self._builder.call(self._llvm_module.get_global("cy_dict_key_ref"), [dict_ptr, idx], name=f"{name}_key_raw")
        value_raw = self._builder.call(self._llvm_module.get_global("cy_dict_value_ref"), [dict_ptr, idx], name=f"{name}_value_raw")
        key_ptr = self._builder.bitcast(key_raw, ll.PointerType(key_type), name=f"{name}_key")
        value_ptr = self._builder.bitcast(value_raw, ll.PointerType(value_type), name=f"{name}_value")
        key = self._builder.load(key_ptr, name=f"{name}_key_value")
        value = self._builder.load(value_ptr, name=f"{name}_value")
        key = self._retain_value_for_container_boundary(key, dict_type.key)
        value = self._retain_value_for_container_boundary(
            value,
            dict_type.value,
            clean_callable=value_callable_clean,
            list_elem_callable_abi=value_list_elem_callable_abi,
            tuple_elem_callable_abis=value_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
        )
        self._emit_dict_set(copied, key, value, key_type, value_type)
        next_idx = self._builder.add(idx, ll.Constant(self._int64, 1), name=f"{name}_next_idx")
        self._builder.store(next_idx, idx_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)
        return copied
