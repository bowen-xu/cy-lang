"""LLVM lowering helpers for dict runtime calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.codegen.callable_storage_meta import child_callable_storage_abi
from cyc.codegen.callable_storage_meta import bind_dict_metadata_from_meta
from cyc.codegen.callable_storage_meta import bind_dict_value_metadata_from_meta
from cyc.codegen.callable_storage_meta import dict_value_callable_storage_abi
from cyc.codegen.callable_storage_meta import projected_dict_value_fields
from cyc.codegen.callable_storage_meta import with_projected_callable_storage_fields
from cyc.hir.nodes import HirCrefType, HirDictType, HirFuncType, HirListType, HirRefType, HirTupleType
from cyc.mir.callable_storage_abi import CallableStorageAbi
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

        meta = with_projected_callable_storage_fields(meta)

        if instr.opcode == Opcode.DICT_NEW:
            key_type = self._llvm_type(meta.get("key_type"))
            value_callable_clean = meta.get("value_callable_abi") == "clean"
            value_list_elem_callable_abi = meta.get("value_list_elem_callable_abi")
            value_tuple_elem_callable_abis = meta.get("value_tuple_elem_callable_abis")
            value_tuple_elem_list_elem_callable_abis = meta.get("value_tuple_elem_list_elem_callable_abis")
            value_tuple_elem_tuple_elem_callable_abis = meta.get("value_tuple_elem_tuple_elem_callable_abis")
            value_tuple_elem_dict_value_callable_abis = meta.get("value_tuple_elem_dict_value_callable_abis")
            value_storage_abi = dict_value_callable_storage_abi(meta)
            value_type = self._llvm_dict_value_type(
                meta.get("value_type"),
                callable_storage_abi=value_storage_abi,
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
            self._bind_dict_metadata_from_meta(instr.dest, meta)
            for key_var, value_var in meta.get("entries", []):
                key = self._get_operand(MirOperand(kind="var", value=key_var))
                value = self._get_operand(MirOperand(kind="var", value=value_var))
                key = self._retain_value_for_container_boundary(key, meta.get("key_type"), key_var)
                value = self._retain_value_for_container_boundary(
                    value,
                    meta.get("value_type"),
                    value_var,
                    callable_storage_abi=value_storage_abi,
                    clean_callable=value_callable_clean,
                    list_elem_callable_abi=value_list_elem_callable_abi,
                    tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                    tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
                    tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
                    tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
                )
                self._emit_dict_set(dict_ptr, key, value, key_type, value_type)
            return True

        if instr.opcode == Opcode.DICT_COPY:
            source = self._get_operand(instr.lhs)
            dict_type = meta.get("type")
            copied = self._emit_dict_copy_value(
                source,
                dict_type,
                "dict_copy",
                callable_storage_abi=dict_value_callable_storage_abi(meta),
                value_callable_abi=meta.get("value_callable_abi"),
                value_list_elem_callable_abi=meta.get("value_list_elem_callable_abi"),
                value_tuple_elem_callable_abis=meta.get("value_tuple_elem_callable_abis"),
                value_tuple_elem_list_elem_callable_abis=meta.get("value_tuple_elem_list_elem_callable_abis"),
                value_tuple_elem_tuple_elem_callable_abis=meta.get("value_tuple_elem_tuple_elem_callable_abis"),
                value_tuple_elem_dict_value_callable_abis=meta.get("value_tuple_elem_dict_value_callable_abis"),
            )
            self._bind_mir_var(instr.dest, copied)
            instr.dest._dict_owned = True
            self._bind_dict_metadata_from_meta(instr.dest, meta)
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
            value_storage_abi = dict_value_callable_storage_abi(meta)
            value_type = self._llvm_dict_value_type(
                meta.get("value_type"),
                callable_storage_abi=value_storage_abi,
                clean_callable=value_callable_clean,
                tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
            )
            key = self._retain_value_for_container_boundary(key, meta.get("key_type"), key_var)
            value = self._retain_value_for_container_boundary(
                value,
                meta.get("value_type"),
                value_var,
                callable_storage_abi=value_storage_abi,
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
                callable_storage_abi=value_storage_abi,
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
                    callable_storage_abi=dict_value_callable_storage_abi(meta),
                    clean_callable=meta.get("value_callable_abi") == "clean",
                    tuple_elem_callable_abis=meta.get("value_tuple_elem_callable_abis"),
                    tuple_elem_tuple_elem_callable_abis=meta.get("value_tuple_elem_tuple_elem_callable_abis"),
                )
            )
            self._bind_dict_value_metadata_from_meta(instr.dest, meta)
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
                    callable_storage_abi=dict_value_callable_storage_abi(meta),
                    clean_callable=meta.get("value_callable_abi") == "clean",
                    tuple_elem_callable_abis=meta.get("value_tuple_elem_callable_abis"),
                    tuple_elem_tuple_elem_callable_abis=meta.get("value_tuple_elem_tuple_elem_callable_abis"),
                )
            )
            self._bind_dict_value_metadata_from_meta(instr.dest, meta)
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
                value_tuple_elem_list_elem_callable_abis=meta.get("value_tuple_elem_list_elem_callable_abis"),
                value_tuple_elem_tuple_elem_callable_abis=meta.get("value_tuple_elem_tuple_elem_callable_abis"),
                value_tuple_elem_dict_value_callable_abis=meta.get("value_tuple_elem_dict_value_callable_abis"),
                callable_storage_abi=dict_value_callable_storage_abi(meta),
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

    def _bind_dict_value_metadata_from_meta(self, var, meta: dict) -> None:
        bind_dict_value_metadata_from_meta(var, meta)

    def _bind_dict_metadata_from_meta(self, var, meta: dict) -> None:
        bind_dict_metadata_from_meta(var, meta)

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
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
    ) -> ll.Type:
        if isinstance(hir_type, HirFuncType) and (
            clean_callable
            or (callable_storage_abi is not None and callable_storage_abi.kind == "callable")
        ):
            return self._llvm_clean_callable_type(hir_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and isinstance(getattr(hir_type, "inner", None), HirFuncType)
            and callable_storage_abi is not None
            and callable_storage_abi.kind == "ref"
            and bool(callable_storage_abi.children)
            and callable_storage_abi.children[0] is not None
            and callable_storage_abi.children[0].kind == "callable"
        ):
            return ll.PointerType(self._llvm_clean_callable_type(hir_type.inner))
        if isinstance(hir_type, HirTupleType) and (
            tuple_elem_callable_abis is not None
            or tuple_elem_tuple_elem_callable_abis is not None
            or (callable_storage_abi is not None and callable_storage_abi.kind == "tuple")
        ):
            return self._llvm_tuple_type_for_abi(
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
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
        callable_storage_abi: CallableStorageAbi | None = None,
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
        value_storage_abi = (
            callable_storage_abi
            or child_callable_storage_abi(getattr(source_var, "callable_storage_abi", None), "dict_value")
        )
        projected = projected_dict_value_fields(value_storage_abi)

        def pick(projected_key: str, provided, source_attr: str):
            return projected.get(projected_key) or provided or getattr(source_var, source_attr, None)

        return self._emit_dict_copy_value(
            dict_ptr,
            dict_type,
            "dict_retain",
            callable_storage_abi=value_storage_abi,
            value_callable_abi=pick("value_callable_abi", value_callable_abi, "dict_value_callable_abi"),
            value_list_elem_callable_abi=pick(
                "value_list_elem_callable_abi",
                value_list_elem_callable_abi,
                "dict_value_list_elem_callable_abi",
            ),
            value_tuple_elem_callable_abis=pick(
                "value_tuple_elem_callable_abis",
                value_tuple_elem_callable_abis,
                "dict_value_tuple_elem_callable_abis",
            ),
            value_tuple_elem_list_elem_callable_abis=pick(
                "value_tuple_elem_list_elem_callable_abis",
                value_tuple_elem_list_elem_callable_abis,
                "dict_value_tuple_elem_list_elem_callable_abis",
            ),
            value_tuple_elem_tuple_elem_callable_abis=pick(
                "value_tuple_elem_tuple_elem_callable_abis",
                value_tuple_elem_tuple_elem_callable_abis,
                "dict_value_tuple_elem_tuple_elem_callable_abis",
            ),
            value_tuple_elem_dict_value_callable_abis=pick(
                "value_tuple_elem_dict_value_callable_abis",
                value_tuple_elem_dict_value_callable_abis,
                "dict_value_tuple_elem_dict_value_callable_abis",
            ),
        )

    def _emit_dict_copy_value(
        self,
        dict_ptr: ll.Value,
        dict_type: HirDictType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ll.Value:
        projected = projected_dict_value_fields(callable_storage_abi)
        value_callable_abi = projected.get("value_callable_abi") or value_callable_abi
        value_list_elem_callable_abi = (
            projected.get("value_list_elem_callable_abi") or value_list_elem_callable_abi
        )
        value_tuple_elem_callable_abis = (
            projected.get("value_tuple_elem_callable_abis") or value_tuple_elem_callable_abis
        )
        value_tuple_elem_list_elem_callable_abis = (
            projected.get("value_tuple_elem_list_elem_callable_abis")
            or value_tuple_elem_list_elem_callable_abis
        )
        value_tuple_elem_tuple_elem_callable_abis = (
            projected.get("value_tuple_elem_tuple_elem_callable_abis")
            or value_tuple_elem_tuple_elem_callable_abis
        )
        value_tuple_elem_dict_value_callable_abis = (
            projected.get("value_tuple_elem_dict_value_callable_abis")
            or value_tuple_elem_dict_value_callable_abis
        )
        key_type = self._llvm_type(dict_type.key)
        value_callable_clean = value_callable_abi == "clean"
        value_type = self._llvm_dict_value_type(
            dict_type.value,
            callable_storage_abi=callable_storage_abi,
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
            callable_storage_abi=callable_storage_abi,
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
