"""LLVM lowering helpers for memory and pointer MIR opcodes."""

from __future__ import annotations

from cyc.codegen.callable_storage_meta import dict_value_callable_storage_abi
from cyc.codegen.callable_storage_meta import list_element_callable_storage_abi
from cyc.codegen.callable_storage_meta import set_element_callable_storage_abi
from cyc.codegen.callable_storage_meta import tuple_child_callable_storage_metadata
from cyc.hir.nodes import HirArrayType, HirCrefType, HirDictType, HirFuncType, HirListType, HirRefType, HirSetType, HirTupleType, HirUrefType
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirOperand, Opcode


class MemoryCodegenMixin:
    """Emit alloca/load/store and pointer address arithmetic instructions."""

    _MEMORY_OPS = {
        Opcode.ALLOCA,
        Opcode.STORE,
        Opcode.LOAD,
        Opcode.PTR_ADD,
        Opcode.PTR_DIFF,
        Opcode.RAW_ALLOC,
        Opcode.RAW_DEALLOC,
        Opcode.GEP,
        Opcode.SLICE_NEW,
        Opcode.CLASS_BASE_ADDR,
    }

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

    def _emit_store(self, instr) -> None:
        src = self._get_operand(instr.lhs)
        dst = self._get_operand(instr.rhs)
        if self._is_llvm_value(dst) and self._is_int_type(dst.type):
            self._trap_if_null(dst, "null_ref_store")
            dst = self._inttoptr(dst, self._ptr_to(self._int64))
        elif self._is_nullable_ref_value(dst):
            self._trap_if_null(dst, "null_ref_store")

        if self._is_llvm_value(src) and self._is_llvm_value(dst):
            if hasattr(dst, "type") and self._is_pointer_type(dst.type):
                target_var = instr.rhs.value if instr.rhs.kind == "var" else None
                dst_pointee = dst.type.pointee
                if isinstance(getattr(target_var, "type", None), (HirRefType, HirCrefType, HirUrefType)):
                    dst_pointee = self._llvm_type_for_mir_var(target_var)
                src = self._coerce_store_value(src, dst_pointee, getattr(target_var, "type", None))
                lhs_var = instr.lhs.value if instr.lhs.kind == "var" else None
                if isinstance(getattr(lhs_var, "type", None), HirFuncType):
                    clean_callable = (
                        self._callable_value_uses_clean_abi(lhs_var)
                        or self._callable_value_uses_clean_abi(target_var)
                    )
                    if not clean_callable:
                        self._reject_legacy_callable_value_generation("callable store value")
                    if bool(getattr(lhs_var, "_callable_env_owned", False)):
                        lhs_var._callable_env_moved = True
                    else:
                        src = self._emit_callable_copy_value(
                            src,
                            lhs_var.type,
                            clean=True,
                        )
                elif isinstance(getattr(lhs_var, "type", None), HirListType):
                    src = self._retain_list_for_value_boundary(
                        src,
                        lhs_var.type,
                        lhs_var,
                        callable_storage_abi=(
                            list_element_callable_storage_abi(getattr(lhs_var, "callable_storage_abi", None))
                            or list_element_callable_storage_abi(getattr(target_var, "callable_storage_abi", None))
                        ),
                    )
                elif isinstance(getattr(lhs_var, "type", None), HirDictType):
                    src = self._retain_dict_for_value_boundary(
                        src,
                        lhs_var.type,
                        lhs_var,
                        callable_storage_abi=(
                            dict_value_callable_storage_abi(getattr(lhs_var, "callable_storage_abi", None))
                            or dict_value_callable_storage_abi(getattr(target_var, "callable_storage_abi", None))
                        ),
                    )
                elif isinstance(getattr(lhs_var, "type", None), HirSetType):
                    src = self._retain_set_for_value_boundary(
                        src,
                        lhs_var.type,
                        lhs_var,
                        callable_storage_abi=(
                            getattr(lhs_var, "callable_storage_abi", None)
                            or getattr(target_var, "callable_storage_abi", None)
                        ),
                    )
                elif (
                    isinstance(getattr(lhs_var, "type", None), HirArrayType)
                    and not isinstance(getattr(target_var, "type", None), (HirRefType, HirCrefType, HirUrefType))
                    and not bool(getattr(lhs_var, "_address_value", False))
                    and not self._store_is_pointer_value(src, dst)
                ):
                    src = self._retain_array_for_value_boundary(
                        src,
                        lhs_var.type,
                        lhs_var,
                        callable_storage_abi=(
                            getattr(lhs_var, "callable_storage_abi", None)
                            or getattr(target_var, "callable_storage_abi", None)
                        ),
                    )
                elif (
                    isinstance(getattr(lhs_var, "type", None), HirTupleType)
                    and not isinstance(getattr(target_var, "type", None), (HirRefType, HirCrefType, HirUrefType))
                    and not bool(getattr(lhs_var, "_address_value", False))
                    and not self._store_is_pointer_value(src, dst)
                ):
                    src = self._retain_tuple_for_value_boundary(
                        src,
                        lhs_var.type,
                        lhs_var,
                        callable_storage_abi=(
                            getattr(lhs_var, "callable_storage_abi", None)
                            or getattr(target_var, "callable_storage_abi", None)
                        ),
                    )
                elif is_variant_family_type(getattr(lhs_var, "type", None)):
                    src = self._retain_variant_for_value_boundary(
                        src,
                        lhs_var.type,
                        lhs_var,
                        callable_storage_abi=(
                            getattr(lhs_var, "callable_storage_abi", None)
                            or getattr(target_var, "callable_storage_abi", None)
                        ),
                    )
            self._store(src, dst)
        else:
            self._store(src, dst)

    def _retain_tuple_for_value_boundary(
        self,
        tuple_value,
        tuple_type: HirTupleType,
        source_var=None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ):
        if self._is_pointer_type(tuple_value.type):
            tuple_value = self._load(tuple_value, name="tuple_value")
        if bool(getattr(source_var, "_tuple_env_owned", False)):
            source_var._tuple_env_moved = True
            return tuple_value
        return self._emit_tuple_copy_value(
            tuple_value,
            tuple_type,
            callable_storage_abi=callable_storage_abi or getattr(source_var, "callable_storage_abi", None),
            tuple_elem_callable_abis=tuple_elem_callable_abis or getattr(source_var, "tuple_elem_callable_abis", None),
            tuple_elem_list_elem_callable_abis=(
                tuple_elem_list_elem_callable_abis
                or getattr(source_var, "tuple_elem_list_elem_callable_abis", None)
            ),
            tuple_elem_tuple_elem_callable_abis=(
                tuple_elem_tuple_elem_callable_abis
                or getattr(source_var, "tuple_elem_tuple_elem_callable_abis", None)
            ),
            tuple_elem_dict_value_callable_abis=(
                tuple_elem_dict_value_callable_abis
                or getattr(source_var, "tuple_elem_dict_value_callable_abis", None)
            ),
        )

    def _store_is_pointer_value(self, src, dst) -> bool:
        return (
            self._is_pointer_type(src.type)
            and self._is_pointer_type(dst.type)
            and self._is_pointer_type(dst.type.pointee)
            and src.type == dst.type.pointee
        )

    def _emit_tuple_copy_value(
        self,
        tuple_value,
        tuple_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ):
        copied = tuple_value
        for index, element_type in enumerate(tuple_type.elements):
            elem_meta = tuple_child_callable_storage_metadata(
                index,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            if elem_meta.get("callable_storage_abi") is not None:
                copied = self._emit_tuple_element_copy(
                    copied,
                    index,
                    element_type,
                    callable_storage_abi=elem_meta.get("callable_storage_abi"),
                )
                continue
            copied = self._emit_tuple_element_copy(
                copied,
                index,
                element_type,
                callable_storage_abi=elem_meta.get("callable_storage_abi"),
                callable_abi=elem_meta.get("callable_abi"),
                list_elem_callable_abi=elem_meta.get("list_elem_callable_abi"),
                tuple_elem_callable_abis=elem_meta.get("tuple_elem_callable_abis"),
                dict_value_callable_abi=elem_meta.get("dict_value_callable_abi"),
            )
        return copied

    def _emit_tuple_element_copy(
        self,
        tuple_value,
        index: int,
        element_type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ):
        if isinstance(element_type, HirFuncType):
            clean = self._callable_metadata_uses_clean_abi(
                callable_abi=callable_abi,
                callable_storage_abi=callable_storage_abi,
            )
            if not clean:
                self._reject_legacy_callable_value_generation("tuple callable element copy")
            element = self._extract_value(tuple_value, index, name="tuple_copy_callable")
            copied = self._emit_callable_copy_value(
                element,
                element_type,
                clean=True,
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        if isinstance(element_type, HirListType):
            element = self._extract_value(tuple_value, index, name="tuple_copy_list")
            copied = self._emit_list_copy_value(
                element,
                element_type,
                "tuple_copy_list",
                callable_storage_abi=list_element_callable_storage_abi(callable_storage_abi),
                elem_callable_abi=list_elem_callable_abi,
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        if isinstance(element_type, HirDictType):
            element = self._extract_value(tuple_value, index, name="tuple_copy_dict")
            dict_value_type = element_type.value
            copied = self._emit_dict_copy_value(
                element,
                element_type,
                "tuple_copy_dict",
                callable_storage_abi=dict_value_callable_storage_abi(callable_storage_abi),
                value_callable_abi=(
                    dict_value_callable_abi if isinstance(dict_value_type, HirFuncType) else None
                ),
                value_list_elem_callable_abi=(
                    dict_value_callable_abi if isinstance(dict_value_type, (HirListType, HirDictType)) else None
                ),
                value_tuple_elem_callable_abis=(
                    self._dict_value_tuple_callable_abis_for_clean_signature(element_type)
                    if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                    else None
                ),
                value_tuple_elem_list_elem_callable_abis=(
                    self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(element_type)
                    if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                    else None
                ),
                value_tuple_elem_tuple_elem_callable_abis=(
                    self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(element_type)
                    if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                    else None
                ),
                value_tuple_elem_dict_value_callable_abis=(
                    self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(element_type)
                    if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                    else None
                ),
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        if isinstance(element_type, HirSetType):
            element = self._extract_value(tuple_value, index, name="tuple_copy_set")
            copied = self._emit_set_copy_value(
                element,
                element_type,
                "tuple_copy_set",
                callable_storage_abi=set_element_callable_storage_abi(callable_storage_abi),
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        if isinstance(element_type, HirArrayType):
            element = self._extract_value(tuple_value, index, name="tuple_copy_array")
            copied = self._retain_array_for_value_boundary(
                element,
                element_type,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None and callable_storage_abi.kind == "array"
                    else None
                ),
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        if is_variant_family_type(element_type):
            element = self._extract_value(tuple_value, index, name="tuple_copy_variant")
            copied = self._retain_variant_for_value_boundary(
                element,
                element_type,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None and callable_storage_abi.kind == "variant"
                    else None
                ),
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        if isinstance(element_type, HirTupleType):
            element = self._extract_value(tuple_value, index, name="tuple_copy_nested")
            copied = self._emit_tuple_copy_value(
                element,
                element_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
            )
            return self._insert_value(tuple_value, copied, index, name="tuple_copy_value")
        return tuple_value

    def _coerce_store_value(self, src, dst_pointee, dst_hir_type=None):
        if (
            self._is_pointer_type(src.type)
            and not self._is_pointer_type(dst_pointee)
            and hasattr(src.type, "pointee")
            and str(src.type.pointee) == str(dst_pointee)
        ):
            src = self._load(src, name="agg_copy")
        elif self._is_pointer_type(src.type) and (self._is_array_type(dst_pointee) or self._is_literal_struct_type(dst_pointee)):
            src = self._load(self._bitcast(src, self._ptr_to(dst_pointee), name="agg_copy_ptr"), name="agg_copy")
        if self._is_int_type(src.type) and self._is_literal_struct_type(dst_pointee) and str(dst_pointee) == str(self._vref_type):
            src = self._null(self._vref_type)
        if self._is_int_type(dst_pointee) and self._is_pointer_type(src.type):
            return self._ptrtoint(src, dst_pointee)
        if self._is_int_type(src.type) and self._is_pointer_type(dst_pointee):
            return self._inttoptr(src, dst_pointee)
        if self._is_pointer_type(src.type) and src.type != dst_pointee:
            return self._bitcast(src, dst_pointee)
        if hasattr(src.type, "elements") and hasattr(dst_pointee, "elements") and str(src.type) == str(dst_pointee):
            return src
        if src.type != dst_pointee:
            return self._coerce_value_to_type(
                src,
                dst_pointee,
                target_unsigned=self._is_unsigned_type(dst_hir_type),
            )
        return src

    def _emit_load(self, instr) -> None:
        ptr = self._get_operand(instr.lhs)
        if self._is_int_type(ptr.type):
            self._trap_if_null(ptr, "null_ref_load")
            ptr = self._inttoptr(ptr, self._ptr_to(self._int64))
        elif self._is_nullable_ref_value(ptr):
            self._trap_if_null(ptr, "null_ref_load")
        if self._is_alloca_value(ptr) or hasattr(ptr, "type") and self._is_pointer_type(ptr.type):
            result = self._load(ptr, name=instr.dest.name.strip("%"))
            result = self._annotate_pointer_from_hir_type(result, instr.dest)
            self._mark_unsigned(result, instr.dest.type)
        elif hasattr(ptr, "type"):
            raise TypeError(f"Cannot load from non-pointer value {ptr} of type {ptr.type}")
        else:
            raise TypeError(f"Cannot load from operand without LLVM type: {ptr}")
        self._bind_mir_var(instr.dest, result)

    def _annotate_pointer_from_hir_type(self, value, var):
        """Reattach Cy pointee metadata to an opaque pointer value when MIR knows it."""

        if not (hasattr(value, "type") and self._is_pointer_type(value.type)):
            return value
        if hasattr(value.type, "pointee"):
            return value
        hir_type = getattr(var, "type", None)
        target_pointee = None
        if isinstance(hir_type, (HirRefType, HirCrefType, HirUrefType)):
            target_pointee = self._llvm_type(hir_type.inner)
        elif isinstance(hir_type, (HirArrayType, HirTupleType)) or is_variant_family_type(hir_type):
            target_pointee = self._llvm_type_for_mir_var(var)
        if target_pointee is None:
            return value
        return self._bitcast(
            value,
            self._ptr_to(target_pointee),
            name=f"{getattr(var, 'name', 'ptr').strip('%')}_typed",
        )

    def _emit_ptr_add(self, instr) -> None:
        ptr = self._get_operand(instr.lhs)
        offset = self._get_operand(instr.rhs)
        if self._is_int_type(ptr.type):
            self._trap_if_null(ptr, "null_ref_ptradd")
            target_type = self._llvm_type_for_mir_var(instr.dest)
            ptr_type = target_type if self._is_pointer_type(target_type) else self._ptr_to(self._int64)
            ptr = self._inttoptr(ptr, ptr_type)
        elif self._is_nullable_ref_value(ptr):
            self._trap_if_null(ptr, "null_ref_ptradd")
        if not self._is_pointer_type(ptr.type):
            raise TypeError(f"PTR_ADD requires pointer, got {ptr.type}")
        if not self._is_int_type(offset.type):
            raise TypeError(f"PTR_ADD offset must be integer, got {offset.type}")
        if offset.type.width != self._int64.width:
            offset = self._coerce_value_to_type(offset, self._int64)
        result = self._gep(ptr, [offset], name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, result)

    def _emit_ptr_diff(self, instr) -> None:
        left = self._get_operand(instr.lhs)
        right = self._get_operand(instr.rhs)
        if not self._is_pointer_type(left.type) or not self._is_pointer_type(right.type):
            raise TypeError(f"PTR_DIFF requires pointers, got {left.type} and {right.type}")
        self._trap_if_null(left, "null_ref_ptrdiff_left")
        self._trap_if_null(right, "null_ref_ptrdiff_right")
        left_addr = self._ptrtoint(left, self._int64, name=f"{instr.dest.name.strip('%')}_left_addr")
        right_addr = self._ptrtoint(right, self._int64, name=f"{instr.dest.name.strip('%')}_right_addr")
        byte_diff = self._sub(left_addr, right_addr, name=f"{instr.dest.name.strip('%')}_byte_diff")
        elem_size = self._abi_sizeof(left.type.pointee)
        result = self._sdiv(byte_diff, self._const_i64(elem_size), name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, result)

    def _emit_raw_alloc(self, instr) -> None:
        count = self._get_operand(instr.lhs)
        if not self._is_int_type(count.type):
            raise TypeError(f"alloc count must be integer, got {count.type}")
        if count.type.width != self._int64.width:
            count = self._coerce_value_to_type(count, self._int64)
        elem_type = instr.rhs.value if instr.rhs is not None else None
        result_type = self._llvm_type_for_mir_var(instr.dest)
        llvm_elem_type = result_type.pointee if self._is_pointer_type(result_type) else self._llvm_type(elem_type)
        if self._is_void_type(llvm_elem_type):
            llvm_elem_type = self._int8
        raw = self._call(
            self._get_global("cy_alloc"),
            [self._const_i64(self._abi_sizeof(llvm_elem_type)), count],
            name=f"{instr.dest.name.strip('%')}_raw",
        )
        result = self._bitcast(raw, result_type, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, result)

    def _emit_raw_dealloc(self, instr) -> None:
        ptr = self._get_operand(instr.lhs)
        if self._is_int_type(ptr.type):
            self._trap_if_null(ptr, "null_dealloc")
            ptr = self._inttoptr(ptr, self._ptr_to(self._int8))
        elif self._is_nullable_ref_value(ptr):
            self._trap_if_null(ptr, "null_dealloc")
        if not self._is_pointer_type(ptr.type):
            raise TypeError(f"dealloc requires pointer, got {ptr.type}")
        raw = self._bitcast(ptr, self._ptr_to(self._int8), name="raw_dealloc_ptr")
        self._call(self._get_global("cy_dealloc"), [raw])

    def _emit_gep(self, instr) -> None:
        ptr = self._get_operand(instr.lhs)
        ptr = self._annotate_pointer_from_hir_type(ptr, getattr(instr.lhs, "value", None))
        idx_value = instr.rhs.value if instr.rhs else 0
        if instr.rhs and instr.rhs.kind == "var":
            idx = self._get_operand(instr.rhs)
            if self._is_int_type(idx.type) and idx.type.width != self._int32.width:
                idx = self._coerce_value_to_type(idx, self._int32)
        else:
            idx = self._const_i32(idx_value)
        result = self._gep(ptr, [self._const_i32(0), idx], name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, result)

    def _emit_class_base_addr(self, instr) -> None:
        ptr = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        actual_name = self._type_name(meta.get("actual_type"))
        target_name = self._type_name(meta.get("target_type"))
        adjusted = self._adjust_class_pointer(ptr, actual_name, target_name)
        target_type = self._llvm_type(instr.dest.type)
        if not self._is_pointer_type(target_type):
            target_type = self._ptr_to(target_type)
        adjusted = self._coerce_value_to_type(adjusted, target_type)
        self._bind_mir_var(instr.dest, adjusted)
