"""LLVM lowering helpers for list runtime calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.codegen.callable_storage_meta import array_element_callable_storage_abi
from cyc.codegen.callable_storage_meta import dict_value_callable_storage_abi
from cyc.codegen.callable_storage_meta import bind_list_element_metadata_from_meta
from cyc.codegen.callable_storage_meta import bind_list_metadata_from_meta
from cyc.codegen.callable_storage_meta import list_element_callable_storage_abi
from cyc.codegen.callable_storage_meta import projected_list_element_fields
from cyc.codegen.callable_storage_meta import ref_inner_callable_storage_abi
from cyc.codegen.callable_storage_meta import with_projected_callable_storage_fields
from cyc.hir.nodes import HirArrayType, HirCrefType, HirDictType, HirFuncType, HirListType, HirRefType, HirSetType, HirTupleType
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirOperand, Opcode


class ListContainerCodegenMixin:
    """Codegen helpers for heap-backed list values."""

    _LIST_CONTAINER_OPS = {
        Opcode.LIST_NEW,
        Opcode.LIST_COPY,
        Opcode.LIST_APPEND,
        Opcode.LIST_GET_ADDR,
        Opcode.LIST_LEN,
        Opcode.LIST_CONCAT,
        Opcode.LIST_SLICE,
        Opcode.LIST_SET_SLICE,
    }

    def _emit_list_container_instr(self, instr, meta: dict) -> bool:
        if instr.opcode not in self._LIST_CONTAINER_OPS:
            return False

        meta = with_projected_callable_storage_fields(meta)

        if instr.opcode == Opcode.LIST_NEW:
            elem_type = meta.get("elem_type")
            elem_callable_clean = meta.get("elem_callable_abi") == "clean"
            elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_callable_abis")
            elem_tuple_elem_list_elem_callable_abis = meta.get("elem_tuple_elem_list_elem_callable_abis")
            elem_tuple_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_tuple_elem_callable_abis")
            elem_tuple_elem_dict_value_callable_abis = meta.get("elem_tuple_elem_dict_value_callable_abis")
            elem_list_elem_callable_abi = meta.get("elem_list_elem_callable_abi")
            elem_dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
            elem_dict_value_list_elem_callable_abi = meta.get("elem_dict_value_list_elem_callable_abi")
            elem_dict_value_tuple_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_callable_abis")
            elem_dict_value_tuple_elem_list_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
            elem_dict_value_tuple_elem_tuple_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
            elem_dict_value_tuple_elem_dict_value_callable_abis = meta.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
            elem_storage_abi = list_element_callable_storage_abi(meta)
            llvm_elem_type = self._llvm_list_elem_type_from_meta(meta)
            create = self._llvm_module.get_global("cy_list_create")
            list_ptr = self._builder.call(create, [
                ll.Constant(self._int64, self._abi_sizeof(llvm_elem_type)),
            ], name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, list_ptr)
            self._bind_list_metadata_from_meta(instr.dest, meta)
            for value_var in meta.get("values", []):
                value = self._get_operand(MirOperand(kind="var", value=value_var))
                value = self._retain_value_for_container_boundary(
                    value,
                    elem_type,
                    value_var,
                    callable_storage_abi=elem_storage_abi,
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
                self._emit_list_append(list_ptr, value, llvm_elem_type)
            return True

        if instr.opcode == Opcode.LIST_COPY:
            source = self._get_operand(instr.lhs)
            list_type = meta.get("type") or getattr(instr.dest, "type", None)
            if not isinstance(list_type, HirListType):
                self._bind_mir_var(instr.dest, source)
                return True
            copied = self._emit_list_copy_value(
                source,
                list_type,
                "list_copy",
                callable_storage_abi=list_element_callable_storage_abi(meta),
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
            instr.dest._list_owned = True
            self._bind_list_metadata_from_meta(instr.dest, meta)
            return True

        if instr.opcode == Opcode.LIST_APPEND:
            list_ptr = self._get_operand(instr.lhs)
            value_var = meta.get("value")
            value = self._get_operand(MirOperand(kind="var", value=value_var))
            elem_type = meta.get("elem_type")
            elem_callable_clean = meta.get("elem_callable_abi") == "clean"
            elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_callable_abis")
            elem_tuple_elem_list_elem_callable_abis = meta.get("elem_tuple_elem_list_elem_callable_abis")
            elem_tuple_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_tuple_elem_callable_abis")
            elem_tuple_elem_dict_value_callable_abis = meta.get("elem_tuple_elem_dict_value_callable_abis")
            elem_list_elem_callable_abi = meta.get("elem_list_elem_callable_abi")
            elem_dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
            elem_dict_value_list_elem_callable_abi = meta.get("elem_dict_value_list_elem_callable_abi")
            elem_dict_value_tuple_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_callable_abis")
            elem_dict_value_tuple_elem_list_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
            elem_dict_value_tuple_elem_tuple_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
            elem_dict_value_tuple_elem_dict_value_callable_abis = meta.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
            elem_storage_abi = list_element_callable_storage_abi(meta)
            llvm_elem_type = self._llvm_list_elem_type_from_meta(meta)
            value = self._retain_value_for_container_boundary(
                value,
                elem_type,
                value_var,
                callable_storage_abi=elem_storage_abi,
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
            self._emit_list_append(list_ptr, value, llvm_elem_type)
            return True

        if instr.opcode == Opcode.LIST_GET_ADDR:
            list_ptr = self._get_operand(instr.lhs)
            idx = self._coerce_index_to_i64(self._get_operand(MirOperand(kind="var", value=meta.get("index"))))
            fn = self._llvm_module.get_global("cy_list_get_ref")
            raw = self._builder.call(fn, [list_ptr, idx], name="list_elem_raw")
            elem_ptr_type = ll.PointerType(
                self._llvm_list_elem_type_from_meta(meta)
            )
            self._bind_list_element_metadata_from_meta(instr.dest, meta)
            self._bind_mir_var(instr.dest, self._builder.bitcast(raw, elem_ptr_type, name=instr.dest.name.strip("%")))
            return True

        if instr.opcode == Opcode.LIST_LEN:
            list_ptr = self._get_operand(instr.lhs)
            fn = self._llvm_module.get_global("cy_list_len")
            self._bind_mir_var(instr.dest, self._builder.call(fn, [list_ptr], name=instr.dest.name.strip("%")))
            return True

        if instr.opcode == Opcode.LIST_CONCAT:
            elem_type = meta.get("elem_type")
            elem_callable_clean = meta.get("elem_callable_abi") == "clean"
            elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_callable_abis")
            elem_tuple_elem_list_elem_callable_abis = meta.get("elem_tuple_elem_list_elem_callable_abis")
            elem_tuple_elem_tuple_elem_callable_abis = meta.get("elem_tuple_elem_tuple_elem_callable_abis")
            elem_tuple_elem_dict_value_callable_abis = meta.get("elem_tuple_elem_dict_value_callable_abis")
            elem_list_elem_callable_abi = meta.get("elem_list_elem_callable_abi")
            elem_dict_value_callable_abi = meta.get("elem_dict_value_callable_abi")
            elem_dict_value_list_elem_callable_abi = meta.get("elem_dict_value_list_elem_callable_abi")
            elem_dict_value_tuple_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_callable_abis")
            elem_dict_value_tuple_elem_list_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
            elem_dict_value_tuple_elem_tuple_elem_callable_abis = meta.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
            elem_dict_value_tuple_elem_dict_value_callable_abis = meta.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
            elem_storage_abi = list_element_callable_storage_abi(meta)
            llvm_elem_type = self._llvm_list_elem_type_from_meta(meta)
            create = self._llvm_module.get_global("cy_list_create")
            result = self._builder.call(create, [
                ll.Constant(self._int64, self._abi_sizeof(llvm_elem_type)),
            ], name=instr.dest.name.strip("%"))
            get_fn = self._llvm_module.get_global("cy_list_get_ref")
            len_fn = self._llvm_module.get_global("cy_list_len")
            left = self._get_operand(instr.lhs)
            right = self._get_operand(MirOperand(kind="var", value=meta.get("right")))
            left_len = self._builder.call(len_fn, [left], name="list_concat_left_len")
            self._emit_list_clone_loop(
                result,
                left,
                left_len,
                get_fn,
                elem_type,
                llvm_elem_type,
                "list_concat_left",
                callable_storage_abi=elem_storage_abi,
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
            right_len = self._builder.call(len_fn, [right], name="list_concat_right_len")
            self._emit_list_clone_loop(
                result,
                right,
                right_len,
                get_fn,
                elem_type,
                llvm_elem_type,
                "list_concat_right",
                callable_storage_abi=elem_storage_abi,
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
            self._bind_mir_var(instr.dest, result)
            self._bind_list_metadata_from_meta(instr.dest, meta)
            return True

        if instr.opcode == Opcode.LIST_SLICE:
            list_ptr = self._get_operand(instr.lhs)
            args = [list_ptr]
            for key in ("start", "stop", "step"):
                args.append(self._coerce_index_to_i64(self._get_operand(MirOperand(kind="var", value=meta.get(key)))))
            args.append(self._slice_flag_i64(meta.get("has_start"), "list_slice_has_start"))
            args.append(self._slice_flag_i64(meta.get("has_stop"), "list_slice_has_stop"))
            fn = self._llvm_module.get_global("cy_list_slice")
            result = self._builder.call(fn, args, name=instr.dest.name.strip("%"))
            self._retain_list_elements_in_place(
                result,
                meta.get("elem_type"),
                "list_slice_retain",
                callable_storage_abi=list_element_callable_storage_abi(meta),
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
            self._bind_mir_var(instr.dest, result)
            self._bind_list_metadata_from_meta(instr.dest, meta)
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
                self._slice_flag_i1(meta.get("has_start"), "list_slice_set_has_start"),
                self._slice_flag_i1(meta.get("has_stop"), "list_slice_set_has_stop"),
                meta.get("elem_type"),
                callable_storage_abi=list_element_callable_storage_abi(meta),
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
            args = [list_ptr, start, stop, step]
            args.append(self._slice_flag_i64(meta.get("has_start"), "list_slice_set_arg_has_start"))
            args.append(self._slice_flag_i64(meta.get("has_stop"), "list_slice_set_arg_has_stop"))
            replacement = self._get_operand(MirOperand(kind="var", value=meta.get("replacement")))
            replacement_clone = None
            if self._list_element_needs_value_retain(meta.get("elem_type")):
                replacement_clone = self._clone_list_with_retained_values(
                    replacement,
                    meta.get("elem_type"),
                    "list_slice_repl_retain",
                    callable_storage_abi=list_element_callable_storage_abi(meta),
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
                replacement = replacement_clone
            if replacement.type != ll.PointerType(self._int8):
                replacement = self._builder.bitcast(replacement, ll.PointerType(self._int8), name="list_slice_repl")
            args.append(replacement)
            fn = self._llvm_module.get_global("cy_list_set_slice")
            self._builder.call(fn, args)
            if replacement_clone is not None:
                free_fn = self._llvm_module.get_global("cy_list_free")
                raw_clone = replacement_clone
                if raw_clone.type != ll.PointerType(self._int8):
                    raw_clone = self._builder.bitcast(raw_clone, ll.PointerType(self._int8), name="list_slice_repl_retain_raw")
                self._builder.call(free_fn, [raw_clone])
            return True

        return False

    def _emit_array_copy(self, instr) -> None:
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        meta = with_projected_callable_storage_fields(meta)
        source = self._get_operand(instr.lhs)
        array_type = meta.get("type") or getattr(instr.dest, "type", None)
        if not isinstance(array_type, HirArrayType):
            self._bind_mir_var(instr.dest, source)
            return
        copied = self._retain_array_for_value_boundary(
            source,
            array_type,
            instr.lhs.value if instr.lhs and instr.lhs.kind == "var" else None,
            callable_storage_abi=meta.get("callable_storage_abi"),
        )
        self._bind_mir_var(instr.dest, copied)

    def _bind_list_metadata_from_meta(self, var, meta: dict) -> None:
        bind_list_metadata_from_meta(var, meta)

    def _bind_list_element_metadata_from_meta(self, var, meta: dict) -> None:
        bind_list_element_metadata_from_meta(var, meta)

    def _slice_flag_i1(self, value, name: str):
        if isinstance(value, bool):
            return ll.Constant(self._int1, int(value))
        flag = self._get_operand(MirOperand(kind="var", value=value))
        if flag.type == self._int1:
            return flag
        return self._builder.icmp_unsigned("!=", flag, ll.Constant(flag.type, 0), name=name)

    def _slice_flag_i64(self, value, name: str):
        flag = self._slice_flag_i1(value, name)
        return self._builder.zext(flag, self._int64, name=f"{name}_i64")

    def _emit_list_append(self, list_ptr: ll.Value, value: ll.Value, elem_type: ll.Type) -> None:
        erased = self._emit_temp_ptr(value, elem_type, "list_append_elem")
        fn = self._llvm_module.get_global("cy_list_append")
        self._builder.call(fn, [list_ptr, erased])

    def _llvm_list_elem_type(
        self,
        hir_type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
    ) -> ll.Type:
        ref_child_abi = ref_inner_callable_storage_abi(callable_storage_abi)
        if isinstance(hir_type, HirFuncType) and (
            clean_callable
            or self._callable_metadata_uses_clean_abi(callable_storage_abi=callable_storage_abi)
        ):
            return self._llvm_clean_callable_type(hir_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and isinstance(getattr(hir_type, "inner", None), HirFuncType)
            and (
                ref_inner_callable_abi == "clean"
                or (
                    ref_child_abi is not None
                    and ref_child_abi.kind == "callable"
                )
            )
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
        if (
            isinstance(hir_type, HirArrayType)
            and callable_storage_abi is not None
            and callable_storage_abi.kind == "array"
        ):
            return self._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)
        return self._llvm_type(hir_type)

    def _list_element_type_metadata(self, meta: dict) -> dict[str, object]:
        return {
            "callable_storage_abi": list_element_callable_storage_abi(meta),
            "clean_callable": meta.get("elem_callable_abi") == "clean",
            "ref_inner_callable_abi": meta.get("elem_ref_inner_callable_abi"),
            "tuple_elem_callable_abis": meta.get("elem_tuple_elem_callable_abis"),
            "tuple_elem_tuple_elem_callable_abis": meta.get("elem_tuple_elem_tuple_elem_callable_abis"),
        }

    def _llvm_list_elem_type_from_meta(self, meta: dict) -> ll.Type:
        return self._llvm_list_elem_type(
            meta.get("elem_type"),
            **self._list_element_type_metadata(meta),
        )

    def _retain_value_for_container_boundary(
        self,
        value: ll.Value,
        hir_type,
        source_var=None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
        dict_value_list_elem_callable_abi: str | None = None,
        dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ll.Value:
        callable_storage_abi = callable_storage_abi or getattr(source_var, "callable_storage_abi", None)
        projected = with_projected_callable_storage_fields(
            {"callable_storage_abi": callable_storage_abi}
        ) if callable_storage_abi is not None else {}
        if isinstance(hir_type, HirFuncType):
            clean = clean_callable or self._callable_metadata_uses_clean_abi(
                callable_abi=projected.get("callable_abi"),
                callable_storage_abi=callable_storage_abi,
            )
            if not clean:
                self._reject_legacy_callable_value_generation("list callable element retain")
            if bool(getattr(source_var, "_callable_env_owned", False)):
                source_var._callable_env_moved = True
                return value
            return self._emit_callable_copy_value(
                value,
                hir_type,
                clean=True,
            )
        if isinstance(hir_type, HirListType):
            nested_elem_callable_abi = None
            nested_elem_list_elem_callable_abi = None
            if isinstance(hir_type.inner, HirFuncType):
                nested_elem_callable_abi = projected.get("elem_callable_abi") or list_elem_callable_abi
            elif isinstance(hir_type.inner, HirListType):
                nested_elem_list_elem_callable_abi = (
                    projected.get("elem_list_elem_callable_abi")
                    or list_elem_callable_abi
                )
            nested_elem_dict_value_callable_abi = None
            nested_elem_dict_value_list_elem_callable_abi = None
            nested_elem_dict_value_tuple_elem_callable_abis = None
            nested_elem_dict_value_tuple_elem_list_elem_callable_abis = None
            nested_elem_dict_value_tuple_elem_tuple_elem_callable_abis = None
            nested_elem_dict_value_tuple_elem_dict_value_callable_abis = None
            if isinstance(hir_type.inner, HirDictType):
                dict_value_type = hir_type.inner.value
                nested_elem_dict_value_callable_abi = (
                    projected.get("elem_dict_value_callable_abi")
                    or dict_value_callable_abi
                    or (list_elem_callable_abi if isinstance(dict_value_type, HirFuncType) else None)
                )
                nested_elem_dict_value_list_elem_callable_abi = (
                    projected.get("elem_dict_value_list_elem_callable_abi")
                    or dict_value_list_elem_callable_abi
                    or (list_elem_callable_abi if isinstance(dict_value_type, (HirListType, HirDictType)) else None)
                )
                nested_elem_dict_value_tuple_elem_callable_abis = (
                    projected.get("elem_dict_value_tuple_elem_callable_abis")
                    or dict_value_tuple_elem_callable_abis
                )
                nested_elem_dict_value_tuple_elem_list_elem_callable_abis = (
                    projected.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
                    or dict_value_tuple_elem_list_elem_callable_abis
                )
                nested_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                    projected.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
                    or dict_value_tuple_elem_tuple_elem_callable_abis
                )
                nested_elem_dict_value_tuple_elem_dict_value_callable_abis = (
                    projected.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
                    or dict_value_tuple_elem_dict_value_callable_abis
                )
            return self._retain_list_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=list_element_callable_storage_abi(callable_storage_abi),
                elem_callable_abi=nested_elem_callable_abi,
                elem_list_elem_callable_abi=nested_elem_list_elem_callable_abi,
                elem_tuple_elem_callable_abis=projected.get("elem_tuple_elem_callable_abis") or tuple_elem_callable_abis,
                elem_tuple_elem_list_elem_callable_abis=(
                    projected.get("elem_tuple_elem_list_elem_callable_abis")
                    or tuple_elem_list_elem_callable_abis
                ),
                elem_tuple_elem_tuple_elem_callable_abis=(
                    projected.get("elem_tuple_elem_tuple_elem_callable_abis")
                    or tuple_elem_tuple_elem_callable_abis
                ),
                elem_tuple_elem_dict_value_callable_abis=(
                    projected.get("elem_tuple_elem_dict_value_callable_abis")
                    or tuple_elem_dict_value_callable_abis
                ),
                elem_dict_value_callable_abi=nested_elem_dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=nested_elem_dict_value_list_elem_callable_abi,
                elem_dict_value_tuple_elem_callable_abis=nested_elem_dict_value_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_list_elem_callable_abis=nested_elem_dict_value_tuple_elem_list_elem_callable_abis,
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=nested_elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_dict_value_callable_abis=nested_elem_dict_value_tuple_elem_dict_value_callable_abis,
            )
        if isinstance(hir_type, HirDictType):
            value_type = hir_type.value
            return self._retain_dict_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=dict_value_callable_storage_abi(callable_storage_abi),
                value_callable_abi=(
                    projected.get("value_callable_abi")
                    or dict_value_callable_abi
                    or (list_elem_callable_abi if isinstance(value_type, HirFuncType) else None)
                    or getattr(source_var, "dict_value_callable_abi", None)
                ),
                value_list_elem_callable_abi=(
                    projected.get("value_list_elem_callable_abi")
                    or dict_value_list_elem_callable_abi
                    or (list_elem_callable_abi if isinstance(value_type, (HirListType, HirDictType)) else None)
                    or getattr(source_var, "dict_value_list_elem_callable_abi", None)
                ),
                value_tuple_elem_callable_abis=(
                    projected.get("value_tuple_elem_callable_abis")
                    or dict_value_tuple_elem_callable_abis
                    or tuple_elem_callable_abis
                ),
                value_tuple_elem_list_elem_callable_abis=(
                    projected.get("value_tuple_elem_list_elem_callable_abis")
                    or dict_value_tuple_elem_list_elem_callable_abis
                    or tuple_elem_list_elem_callable_abis
                ),
                value_tuple_elem_tuple_elem_callable_abis=(
                    projected.get("value_tuple_elem_tuple_elem_callable_abis")
                    or dict_value_tuple_elem_tuple_elem_callable_abis
                    or tuple_elem_tuple_elem_callable_abis
                ),
                value_tuple_elem_dict_value_callable_abis=(
                    projected.get("value_tuple_elem_dict_value_callable_abis")
                    or dict_value_tuple_elem_dict_value_callable_abis
                    or tuple_elem_dict_value_callable_abis
                ),
            )
        if isinstance(hir_type, HirSetType):
            return self._retain_set_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None and callable_storage_abi.kind == "set"
                    else None
                ),
            )
        if isinstance(hir_type, HirArrayType):
            return self._retain_array_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None and callable_storage_abi.kind == "array"
                    else None
                ),
            )
        if is_variant_family_type(hir_type):
            return self._retain_variant_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "variant" else None,
            )
        if isinstance(hir_type, HirTupleType) and self._tuple_member_needs_owned_cleanup(hir_type):
            return self._retain_tuple_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                tuple_elem_callable_abis=projected.get("tuple_elem_callable_abis") or tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=(
                    projected.get("tuple_elem_list_elem_callable_abis")
                    or tuple_elem_list_elem_callable_abis
                ),
                tuple_elem_tuple_elem_callable_abis=(
                    projected.get("tuple_elem_tuple_elem_callable_abis")
                    or tuple_elem_tuple_elem_callable_abis
                ),
                tuple_elem_dict_value_callable_abis=(
                    projected.get("tuple_elem_dict_value_callable_abis")
                    or tuple_elem_dict_value_callable_abis
                ),
            )
        return value

    def _retain_array_for_value_boundary(
        self,
        value: ll.Value,
        array_type: HirArrayType,
        source_var=None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ll.Value:
        size = getattr(array_type, "size", None)
        if size == "..." or size is None:
            raise TypeError(f"Cannot copy array value without concrete size: {array_type}")
        if hasattr(size, "value"):
            size = size.value
        child_abi = array_element_callable_storage_abi(array_type, callable_storage_abi)
        llvm_array_type = self._llvm_type_for_callable_storage_abi(array_type, callable_storage_abi) if callable_storage_abi is not None else self._llvm_type(array_type)
        if getattr(getattr(value, "type", None), "pointee", None) == llvm_array_type:
            value = self._builder.load(value, name="array_retain_load")
        result = ll.Constant(llvm_array_type, None)
        for index in range(int(size)):
            element = self._builder.extract_value(value, index, name=f"array_retain_elem_{index}")
            retained = self._retain_value_for_container_boundary(
                element,
                array_type.inner,
                source_var,
                callable_storage_abi=child_abi,
            )
            retained = self._coerce_value_to_type(retained, llvm_array_type.element)
            result = self._builder.insert_value(result, retained, index, name=f"array_retain_value_{index}")
        return result

    def _list_element_needs_value_retain(self, hir_type) -> bool:
        return (
            isinstance(hir_type, HirFuncType)
            or isinstance(hir_type, HirListType)
            or isinstance(hir_type, HirDictType)
            or isinstance(hir_type, HirSetType)
            or (isinstance(hir_type, HirTupleType) and self._tuple_member_needs_owned_cleanup(hir_type))
        )

    def _retain_list_for_value_boundary(
        self,
        list_ptr: ll.Value,
        list_type: HirListType,
        source_var=None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ll.Value:
        if bool(getattr(source_var, "_list_owned", False)):
            source_var._list_moved = True
            return list_ptr
        elem_storage_abi = (
            callable_storage_abi
            or list_element_callable_storage_abi(getattr(source_var, "callable_storage_abi", None))
        )
        projected = projected_list_element_fields(elem_storage_abi)

        def pick(projected_key: str, provided, source_attr: str):
            return projected.get(projected_key) or provided or getattr(source_var, source_attr, None)

        return self._emit_list_copy_value(
            list_ptr,
            list_type,
            "list_retain",
            callable_storage_abi=elem_storage_abi,
            elem_callable_abi=pick("elem_callable_abi", elem_callable_abi, "list_elem_callable_abi"),
            elem_list_elem_callable_abi=pick(
                "elem_list_elem_callable_abi",
                elem_list_elem_callable_abi,
                "list_elem_list_elem_callable_abi",
            ),
            elem_tuple_elem_callable_abis=pick(
                "elem_tuple_elem_callable_abis",
                elem_tuple_elem_callable_abis,
                "list_elem_tuple_elem_callable_abis",
            ),
            elem_tuple_elem_list_elem_callable_abis=pick(
                "elem_tuple_elem_list_elem_callable_abis",
                elem_tuple_elem_list_elem_callable_abis,
                "list_elem_tuple_elem_list_elem_callable_abis",
            ),
            elem_tuple_elem_tuple_elem_callable_abis=pick(
                "elem_tuple_elem_tuple_elem_callable_abis",
                elem_tuple_elem_tuple_elem_callable_abis,
                "list_elem_tuple_elem_tuple_elem_callable_abis",
            ),
            elem_tuple_elem_dict_value_callable_abis=pick(
                "elem_tuple_elem_dict_value_callable_abis",
                elem_tuple_elem_dict_value_callable_abis,
                "list_elem_tuple_elem_dict_value_callable_abis",
            ),
            elem_dict_value_callable_abi=pick(
                "elem_dict_value_callable_abi",
                elem_dict_value_callable_abi,
                "list_elem_dict_value_callable_abi",
            ),
            elem_dict_value_list_elem_callable_abi=pick(
                "elem_dict_value_list_elem_callable_abi",
                elem_dict_value_list_elem_callable_abi,
                "list_elem_dict_value_list_elem_callable_abi",
            ),
            elem_dict_value_tuple_elem_callable_abis=pick(
                "elem_dict_value_tuple_elem_callable_abis",
                elem_dict_value_tuple_elem_callable_abis,
                "list_elem_dict_value_tuple_elem_callable_abis",
            ),
            elem_dict_value_tuple_elem_list_elem_callable_abis=pick(
                "elem_dict_value_tuple_elem_list_elem_callable_abis",
                elem_dict_value_tuple_elem_list_elem_callable_abis,
                "list_elem_dict_value_tuple_elem_list_elem_callable_abis",
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=pick(
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis",
                elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis",
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=pick(
                "elem_dict_value_tuple_elem_dict_value_callable_abis",
                elem_dict_value_tuple_elem_dict_value_callable_abis,
                "list_elem_dict_value_tuple_elem_dict_value_callable_abis",
            ),
        )

    def _emit_list_copy_value(
        self,
        list_ptr: ll.Value,
        list_type: HirListType,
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
        projected = projected_list_element_fields(callable_storage_abi)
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
        return self._clone_list_with_retained_values(
            list_ptr,
            list_type.inner,
            name,
            callable_storage_abi=callable_storage_abi,
            elem_callable_abi=elem_callable_abi,
            elem_tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            elem_tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
            elem_tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            elem_tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
            elem_list_elem_callable_abi=elem_list_elem_callable_abi,
            elem_dict_value_callable_abi=elem_dict_value_callable_abi,
            elem_dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
            elem_dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
            elem_dict_value_tuple_elem_list_elem_callable_abis=elem_dict_value_tuple_elem_list_elem_callable_abis,
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=elem_dict_value_tuple_elem_tuple_elem_callable_abis,
            elem_dict_value_tuple_elem_dict_value_callable_abis=elem_dict_value_tuple_elem_dict_value_callable_abis,
        )

    def _retain_list_elements_in_place(
        self,
        list_ptr: ll.Value,
        elem_hir_type,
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
    ) -> None:
        projected = projected_list_element_fields(callable_storage_abi)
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
        if not self._list_element_needs_value_retain(elem_hir_type):
            return
        elem_callable_clean = elem_callable_abi == "clean"
        len_fn = self._llvm_module.get_global("cy_list_len")
        get_fn = self._llvm_module.get_global("cy_list_get_ref")
        length = self._builder.call(len_fn, [list_ptr], name=f"{name}_len")
        self._emit_list_retain_loop(
            list_ptr,
            length,
            get_fn,
            elem_hir_type,
            self._llvm_list_elem_type(
                elem_hir_type,
                callable_storage_abi=callable_storage_abi,
                clean_callable=elem_callable_clean,
                tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            ),
            name,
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

    def _clone_list_with_retained_values(
        self,
        list_ptr: ll.Value,
        elem_hir_type,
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
        projected = projected_list_element_fields(callable_storage_abi)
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
        elem_type = self._llvm_list_elem_type(
            elem_hir_type,
            callable_storage_abi=callable_storage_abi,
            clean_callable=elem_callable_clean,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
        )
        create = self._llvm_module.get_global("cy_list_create")
        clone = self._builder.call(create, [
            ll.Constant(self._int64, self._abi_sizeof(elem_type)),
        ], name=name)
        len_fn = self._llvm_module.get_global("cy_list_len")
        get_fn = self._llvm_module.get_global("cy_list_get_ref")
        length = self._builder.call(len_fn, [list_ptr], name=f"{name}_len")
        self._emit_list_clone_loop(
            clone,
            list_ptr,
            length,
            get_fn,
            elem_hir_type,
            elem_type,
            name,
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
        return clone

    def _emit_list_retain_loop(
        self,
        list_ptr: ll.Value,
        length: ll.Value,
        get_fn,
        elem_hir_type,
        elem_type,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
        dict_value_list_elem_callable_abi: str | None = None,
        dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> None:
        current_func = self._builder.function
        cond_block = current_func.append_basic_block(f"{name}_cond")
        body_block = current_func.append_basic_block(f"{name}_body")
        done_block = current_func.append_basic_block(f"{name}_done")
        idx_slot = self._builder.alloca(self._int64, name=f"{name}_idx")
        self._builder.store(ll.Constant(self._int64, 0), idx_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(cond_block)
        idx = self._builder.load(idx_slot, name=f"{name}_idx_value")
        has_next = self._builder.icmp_unsigned("<", idx, length, name=f"{name}_has_next")
        self._builder.cbranch(has_next, body_block, done_block)

        self._builder.position_at_end(body_block)
        raw = self._builder.call(get_fn, [list_ptr, idx], name=f"{name}_elem_raw")
        elem_ptr = self._builder.bitcast(raw, ll.PointerType(elem_type), name=f"{name}_elem")
        elem = self._builder.load(elem_ptr, name=f"{name}_value")
        retained = self._retain_value_for_container_boundary(
            elem,
            elem_hir_type,
            callable_storage_abi=callable_storage_abi,
            clean_callable=clean_callable,
            list_elem_callable_abi=list_elem_callable_abi,
            tuple_elem_callable_abis=tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            dict_value_callable_abi=dict_value_callable_abi,
            dict_value_list_elem_callable_abi=dict_value_list_elem_callable_abi,
            dict_value_tuple_elem_callable_abis=dict_value_tuple_elem_callable_abis,
            dict_value_tuple_elem_list_elem_callable_abis=dict_value_tuple_elem_list_elem_callable_abis,
            dict_value_tuple_elem_tuple_elem_callable_abis=dict_value_tuple_elem_tuple_elem_callable_abis,
            dict_value_tuple_elem_dict_value_callable_abis=dict_value_tuple_elem_dict_value_callable_abis,
        )
        self._builder.store(retained, elem_ptr)
        next_idx = self._builder.add(idx, ll.Constant(self._int64, 1), name=f"{name}_next_idx")
        self._builder.store(next_idx, idx_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)

    def _emit_list_clone_loop(
        self,
        clone: ll.Value,
        source: ll.Value,
        length: ll.Value,
        get_fn,
        elem_hir_type,
        elem_type,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
        dict_value_list_elem_callable_abi: str | None = None,
        dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> None:
        current_func = self._builder.function
        cond_block = current_func.append_basic_block(f"{name}_cond")
        body_block = current_func.append_basic_block(f"{name}_body")
        done_block = current_func.append_basic_block(f"{name}_done")
        idx_slot = self._builder.alloca(self._int64, name=f"{name}_idx")
        self._builder.store(ll.Constant(self._int64, 0), idx_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(cond_block)
        idx = self._builder.load(idx_slot, name=f"{name}_idx_value")
        has_next = self._builder.icmp_unsigned("<", idx, length, name=f"{name}_has_next")
        self._builder.cbranch(has_next, body_block, done_block)

        self._builder.position_at_end(body_block)
        raw = self._builder.call(get_fn, [source, idx], name=f"{name}_elem_raw")
        elem_ptr = self._builder.bitcast(raw, ll.PointerType(elem_type), name=f"{name}_elem")
        elem = self._builder.load(elem_ptr, name=f"{name}_value")
        retained = self._retain_value_for_container_boundary(
            elem,
            elem_hir_type,
            callable_storage_abi=callable_storage_abi,
            clean_callable=clean_callable,
            list_elem_callable_abi=list_elem_callable_abi,
            tuple_elem_callable_abis=tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            dict_value_callable_abi=dict_value_callable_abi,
            dict_value_list_elem_callable_abi=dict_value_list_elem_callable_abi,
            dict_value_tuple_elem_callable_abis=dict_value_tuple_elem_callable_abis,
            dict_value_tuple_elem_list_elem_callable_abis=dict_value_tuple_elem_list_elem_callable_abis,
            dict_value_tuple_elem_tuple_elem_callable_abis=dict_value_tuple_elem_tuple_elem_callable_abis,
            dict_value_tuple_elem_dict_value_callable_abis=dict_value_tuple_elem_dict_value_callable_abis,
        )
        self._emit_list_append(clone, retained, elem_type)
        next_idx = self._builder.add(idx, ll.Constant(self._int64, 1), name=f"{name}_next_idx")
        self._builder.store(next_idx, idx_slot)
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)
