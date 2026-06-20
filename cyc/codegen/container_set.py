"""LLVM lowering helpers for set runtime calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.codegen.callable_storage_meta import child_callable_storage_abi
from cyc.codegen.callable_storage_meta import bind_set_element_metadata_from_meta
from cyc.codegen.callable_storage_meta import bind_set_metadata_from_meta
from cyc.codegen.callable_storage_meta import projected_set_element_fields
from cyc.codegen.callable_storage_meta import with_projected_callable_storage_fields
from cyc.hir.nodes import HirFuncType, HirSetType, HirTupleType
from cyc.mir.callable_storage_abi import CallableStorageAbi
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

        meta = with_projected_callable_storage_fields(meta)

        if instr.opcode == Opcode.SET_NEW:
            elem_callable_clean = meta.get("elem_callable_abi") == "clean"
            elem_storage_abi = child_callable_storage_abi(meta.get("callable_storage_abi"), "set")
            elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_callable_abis")
            elem_tuple_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_tuple_elem_callable_abis")
            elem_type = self._llvm_set_elem_type(
                meta.get("elem_type"),
                callable_storage_abi=elem_storage_abi,
                clean_callable=elem_callable_clean,
                tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            )
            create = self._llvm_module.get_global("cy_set_create")
            hash_fn, eq_fn, dtor_fn = self._hash_lifecycle_callbacks_for_type(
                meta.get("elem_type"),
                callable_storage_abi=elem_storage_abi,
                callable_abi=meta.get("elem_callable_abi"),
                tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=meta.get("elem_tuple_elem_list_elem_callable_abis"),
                tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=meta.get("elem_tuple_elem_dict_value_callable_abis"),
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
            self._bind_set_metadata_from_meta(instr.dest, meta)
            for value_var in meta.get("values", []):
                value = self._get_operand(MirOperand(kind="var", value=value_var))
                value = self._retain_value_for_container_boundary(
                    value,
                    meta.get("elem_type"),
                    value_var,
                    callable_storage_abi=elem_storage_abi,
                    clean_callable=elem_callable_clean,
                    tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                    tuple_elem_list_elem_callable_abis=meta.get("elem_tuple_elem_list_elem_callable_abis"),
                    tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
                    tuple_elem_dict_value_callable_abis=meta.get("elem_tuple_elem_dict_value_callable_abis"),
                    list_elem_callable_abi=meta.get("elem_list_elem_callable_abi"),
                    dict_value_callable_abi=meta.get("elem_dict_value_callable_abi"),
                    dict_value_list_elem_callable_abi=meta.get("elem_dict_value_list_elem_callable_abi"),
                    dict_value_tuple_elem_callable_abis=meta.get("elem_dict_value_tuple_elem_callable_abis"),
                    dict_value_tuple_elem_list_elem_callable_abis=meta.get("elem_dict_value_tuple_elem_list_elem_callable_abis"),
                    dict_value_tuple_elem_tuple_elem_callable_abis=meta.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
                    dict_value_tuple_elem_dict_value_callable_abis=meta.get("elem_dict_value_tuple_elem_dict_value_callable_abis"),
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
                callable_storage_abi=child_callable_storage_abi(meta.get("callable_storage_abi"), "set"),
                elem_callable_abi=meta.get("elem_callable_abi"),
                elem_list_elem_callable_abi=meta.get("elem_list_elem_callable_abi"),
                elem_tuple_elem_callable_abis=meta.get("elem_tuple_elem_callable_abis"),
                elem_tuple_elem_list_elem_callable_abis=meta.get("elem_tuple_elem_list_elem_callable_abis"),
                elem_tuple_elem_tuple_elem_callable_abis=meta.get("elem_tuple_elem_tuple_elem_callable_abis"),
                elem_tuple_elem_dict_value_callable_abis=meta.get("elem_tuple_elem_dict_value_callable_abis"),
                elem_dict_value_callable_abi=meta.get("elem_dict_value_callable_abi"),
                elem_dict_value_list_elem_callable_abi=meta.get("elem_dict_value_list_elem_callable_abi"),
                elem_dict_value_tuple_elem_callable_abis=meta.get("elem_dict_value_tuple_elem_callable_abis"),
                elem_dict_value_tuple_elem_list_elem_callable_abis=meta.get("elem_dict_value_tuple_elem_list_elem_callable_abis"),
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=meta.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
                elem_dict_value_tuple_elem_dict_value_callable_abis=meta.get("elem_dict_value_tuple_elem_dict_value_callable_abis"),
            )
            self._bind_mir_var(instr.dest, copied)
            instr.dest._set_owned = True
            self._bind_set_metadata_from_meta(instr.dest, meta)
            return True

        if instr.opcode == Opcode.SET_ADD:
            set_ptr = self._get_operand(instr.lhs)
            value_var = meta.get("value")
            value = self._get_operand(MirOperand(kind="var", value=value_var))
            elem_callable_clean = meta.get("elem_callable_abi") == "clean"
            elem_storage_abi = child_callable_storage_abi(meta.get("callable_storage_abi"), "set")
            elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_callable_abis")
            elem_tuple_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_tuple_elem_callable_abis")
            value = self._retain_value_for_container_boundary(
                value,
                meta.get("elem_type"),
                value_var,
                callable_storage_abi=elem_storage_abi,
                clean_callable=elem_callable_clean,
                tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=meta.get("elem_tuple_elem_list_elem_callable_abis"),
                tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=meta.get("elem_tuple_elem_dict_value_callable_abis"),
                list_elem_callable_abi=meta.get("elem_list_elem_callable_abi"),
                dict_value_callable_abi=meta.get("elem_dict_value_callable_abi"),
                dict_value_list_elem_callable_abi=meta.get("elem_dict_value_list_elem_callable_abi"),
                dict_value_tuple_elem_callable_abis=meta.get("elem_dict_value_tuple_elem_callable_abis"),
                dict_value_tuple_elem_list_elem_callable_abis=meta.get("elem_dict_value_tuple_elem_list_elem_callable_abis"),
                dict_value_tuple_elem_tuple_elem_callable_abis=meta.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
                dict_value_tuple_elem_dict_value_callable_abis=meta.get("elem_dict_value_tuple_elem_dict_value_callable_abis"),
            )
            self._emit_set_add(
                set_ptr,
                value,
                self._llvm_set_elem_type(
                    meta.get("elem_type"),
                    callable_storage_abi=elem_storage_abi,
                    clean_callable=elem_callable_clean,
                    tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                    tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
                ),
            )
            return True

        if instr.opcode == Opcode.SET_ELEM_ADDR:
            set_ptr = self._get_operand(instr.lhs)
            idx = self._coerce_index_to_i64(self._get_operand(MirOperand(kind="var", value=meta.get("index"))))
            fn = self._llvm_module.get_global("cy_set_elem_ref")
            raw = self._builder.call(fn, [set_ptr, idx], name="set_elem_raw")
            elem_storage_abi = child_callable_storage_abi(meta.get("callable_storage_abi"), "set")
            elem_ptr_type = ll.PointerType(self._llvm_set_elem_type(
                meta.get("elem_type"),
                callable_storage_abi=elem_storage_abi,
                clean_callable=meta.get("elem_callable_abi") == "clean",
                tuple_elem_callable_abis=meta.get("elem_tuple_elem_callable_abis"),
                tuple_elem_tuple_elem_callable_abis=meta.get("elem_tuple_elem_tuple_elem_callable_abis"),
            ))
            self._bind_set_element_metadata_from_meta(instr.dest, meta, elem_storage_abi)
            self._bind_mir_var(instr.dest, self._builder.bitcast(raw, elem_ptr_type, name=instr.dest.name.strip("%")))
            return True

        if instr.opcode == Opcode.SET_CONTAINS:
            set_ptr = self._get_operand(instr.lhs)
            value = self._get_operand(MirOperand(kind="var", value=meta.get("value")))
            value_ptr = self._emit_temp_ptr(
                value,
                self._llvm_set_elem_type(
                    meta.get("elem_type"),
                    callable_storage_abi=child_callable_storage_abi(meta.get("callable_storage_abi"), "set"),
                    clean_callable=meta.get("elem_callable_abi") == "clean",
                    tuple_elem_callable_abis=meta.get("elem_tuple_elem_callable_abis"),
                    tuple_elem_tuple_elem_callable_abis=meta.get("elem_tuple_elem_tuple_elem_callable_abis"),
                ),
                "set_contains_value",
            )
            fn = self._llvm_module.get_global("cy_set_contains")
            result = self._builder.call(fn, [set_ptr, value_ptr], name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, self._bool_from_i64(result, instr.dest.name))
            return True

        if instr.opcode == Opcode.SET_REMOVE:
            set_ptr = self._get_operand(instr.lhs)
            value = self._get_operand(MirOperand(kind="var", value=meta.get("value")))
            value_ptr = self._emit_temp_ptr(
                value,
                self._llvm_set_elem_type(
                    meta.get("elem_type"),
                    callable_storage_abi=child_callable_storage_abi(meta.get("callable_storage_abi"), "set"),
                    clean_callable=meta.get("elem_callable_abi") == "clean",
                    tuple_elem_callable_abis=meta.get("elem_tuple_elem_callable_abis"),
                    tuple_elem_tuple_elem_callable_abis=meta.get("elem_tuple_elem_tuple_elem_callable_abis"),
                ),
                "set_remove_value",
            )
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

    def _bind_set_element_metadata_from_meta(
        self,
        var,
        meta: dict,
        elem_storage_abi: CallableStorageAbi | None,
    ) -> None:
        bind_set_element_metadata_from_meta(var, meta, elem_storage_abi)

    def _bind_set_metadata_from_meta(self, var, meta: dict) -> None:
        bind_set_metadata_from_meta(var, meta)

    def _llvm_set_elem_type(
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
            return self._llvm_callable_type_for_abi(hir_type, clean=True)
        if isinstance(hir_type, HirTupleType) and (
            tuple_elem_callable_abis is not None
            or tuple_elem_tuple_elem_callable_abis is not None
            or
            callable_storage_abi is not None and callable_storage_abi.kind == "tuple"
        ):
            return self._llvm_tuple_type_for_abi(
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            )
        return self._llvm_type(hir_type)

    def _emit_set_add(self, set_ptr: ll.Value, value: ll.Value, elem_type: ll.Type) -> None:
        value_ptr = self._emit_temp_ptr(value, elem_type, "set_add_value")
        fn = self._llvm_module.get_global("cy_set_add")
        self._builder.call(fn, [set_ptr, value_ptr])

    def _retain_set_for_value_boundary(
        self,
        set_ptr: ll.Value,
        set_type: HirSetType,
        source_var=None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ll.Value:
        if bool(getattr(source_var, "_set_owned", False)):
            source_var._set_moved = True
            return set_ptr
        set_storage_abi = callable_storage_abi or getattr(source_var, "callable_storage_abi", None)
        elem_storage_abi = child_callable_storage_abi(set_storage_abi, "set")
        projected = with_projected_callable_storage_fields(
            {"callable_storage_abi": set_storage_abi}
        ) if set_storage_abi is not None else {}

        def pick(projected_key: str, provided, source_attr: str):
            return projected.get(projected_key) or provided or getattr(source_var, source_attr, None)

        return self._emit_set_copy_value(
            set_ptr,
            set_type,
            "set_retain",
            callable_storage_abi=elem_storage_abi,
            elem_callable_abi=pick("elem_callable_abi", elem_callable_abi, "set_elem_callable_abi"),
            elem_list_elem_callable_abi=pick(
                "elem_list_elem_callable_abi",
                elem_list_elem_callable_abi,
                "set_elem_list_elem_callable_abi",
            ),
            elem_tuple_elem_callable_abis=pick(
                "elem_tuple_elem_callable_abis",
                elem_tuple_elem_callable_abis,
                "set_elem_tuple_elem_callable_abis",
            ),
            elem_tuple_elem_list_elem_callable_abis=pick(
                "elem_tuple_elem_list_elem_callable_abis",
                elem_tuple_elem_list_elem_callable_abis,
                "set_elem_tuple_elem_list_elem_callable_abis",
            ),
            elem_tuple_elem_tuple_elem_callable_abis=pick(
                "elem_tuple_elem_tuple_elem_callable_abis",
                elem_tuple_elem_tuple_elem_callable_abis,
                "set_elem_tuple_elem_tuple_elem_callable_abis",
            ),
            elem_tuple_elem_dict_value_callable_abis=pick(
                "elem_tuple_elem_dict_value_callable_abis",
                elem_tuple_elem_dict_value_callable_abis,
                "set_elem_tuple_elem_dict_value_callable_abis",
            ),
            elem_dict_value_callable_abi=pick(
                "elem_dict_value_callable_abi",
                elem_dict_value_callable_abi,
                "set_elem_dict_value_callable_abi",
            ),
            elem_dict_value_list_elem_callable_abi=pick(
                "elem_dict_value_list_elem_callable_abi",
                elem_dict_value_list_elem_callable_abi,
                "set_elem_dict_value_list_elem_callable_abi",
            ),
            elem_dict_value_tuple_elem_callable_abis=pick(
                "elem_dict_value_tuple_elem_callable_abis",
                elem_dict_value_tuple_elem_callable_abis,
                "set_elem_dict_value_tuple_elem_callable_abis",
            ),
            elem_dict_value_tuple_elem_list_elem_callable_abis=pick(
                "elem_dict_value_tuple_elem_list_elem_callable_abis",
                elem_dict_value_tuple_elem_list_elem_callable_abis,
                "set_elem_dict_value_tuple_elem_list_elem_callable_abis",
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=pick(
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis",
                elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                "set_elem_dict_value_tuple_elem_tuple_elem_callable_abis",
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=pick(
                "elem_dict_value_tuple_elem_dict_value_callable_abis",
                elem_dict_value_tuple_elem_dict_value_callable_abis,
                "set_elem_dict_value_tuple_elem_dict_value_callable_abis",
            ),
        )

    def _emit_set_copy_value(
        self,
        set_ptr: ll.Value,
        set_type: HirSetType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ll.Value:
        projected = projected_set_element_fields(callable_storage_abi)
        elem_callable_abi = projected.get("elem_callable_abi") or elem_callable_abi
        elem_list_elem_callable_abi = projected.get("elem_list_elem_callable_abi") or elem_list_elem_callable_abi
        elem_tuple_elem_callable_abis = (
            projected.get("elem_tuple_elem_callable_abis") or elem_tuple_elem_callable_abis
        )
        elem_tuple_elem_list_elem_callable_abis = (
            projected.get("elem_tuple_elem_list_elem_callable_abis") or elem_tuple_elem_list_elem_callable_abis
        )
        elem_tuple_elem_tuple_elem_callable_abis = (
            projected.get("elem_tuple_elem_tuple_elem_callable_abis") or elem_tuple_elem_tuple_elem_callable_abis
        )
        elem_tuple_elem_dict_value_callable_abis = (
            projected.get("elem_tuple_elem_dict_value_callable_abis") or elem_tuple_elem_dict_value_callable_abis
        )
        elem_dict_value_callable_abi = (
            projected.get("elem_dict_value_callable_abi") or elem_dict_value_callable_abi
        )
        elem_dict_value_list_elem_callable_abi = (
            projected.get("elem_dict_value_list_elem_callable_abi") or elem_dict_value_list_elem_callable_abi
        )
        elem_dict_value_tuple_elem_callable_abis = (
            projected.get("elem_dict_value_tuple_elem_callable_abis") or elem_dict_value_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_list_elem_callable_abis = (
            projected.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
            or elem_dict_value_tuple_elem_list_elem_callable_abis
        )
        elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
            projected.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
            or elem_dict_value_tuple_elem_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_dict_value_callable_abis = (
            projected.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
            or elem_dict_value_tuple_elem_dict_value_callable_abis
        )
        elem_callable_clean = elem_callable_abi == "clean"
        elem_type = self._llvm_set_elem_type(
            set_type.inner,
            callable_storage_abi=callable_storage_abi,
            clean_callable=elem_callable_clean,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
        )
        create = self._llvm_module.get_global("cy_set_create")
        hash_fn, eq_fn, dtor_fn = self._hash_lifecycle_callbacks_for_type(
            set_type.inner,
            callable_storage_abi=callable_storage_abi,
            callable_abi=elem_callable_abi,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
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
            callable_storage_abi=callable_storage_abi,
            clean_callable=elem_callable_clean,
            list_elem_callable_abi=elem_list_elem_callable_abi,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
            dict_value_callable_abi=elem_dict_value_callable_abi,
            dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
            dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
            dict_value_tuple_elem_list_elem_callable_abis=elem_dict_value_tuple_elem_list_elem_callable_abis,
            dict_value_tuple_elem_tuple_elem_callable_abis=elem_dict_value_tuple_elem_tuple_elem_callable_abis,
            dict_value_tuple_elem_dict_value_callable_abis=elem_dict_value_tuple_elem_dict_value_callable_abis,
        )
        self._emit_set_add(copied, value, elem_type)
        next_idx = self._builder.add(idx, ll.Constant(self._int64, 1), name=f"{name}_next_idx")
        self._builder.store(next_idx, idx_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)
        return copied
