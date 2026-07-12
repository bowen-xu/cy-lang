"""Memory codegen 的 load_and_pointers 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.memory import (
    HirArrayType,
    HirCrefType,
    HirRefType,
    HirTupleType,
    HirUrefType,
    is_variant_family_type,
)


class _MemoryCodegenLoadAndPointers:
    """封装 memory codegen 的 load_and_pointers 阶段。"""

    def _coerce_store_value(self, src, dst_pointee, dst_hir_type=None):
        if (
            self._is_pointer_type(src.type)
            and not self._is_pointer_type(dst_pointee)
            and hasattr(src.type, "pointee")
            and self._llvm_types_equivalent(src.type.pointee, dst_pointee)
        ):
            src = self._load(src, name="agg_copy")
        elif self._is_pointer_type(src.type) and (self._is_array_type(dst_pointee) or self._is_literal_struct_type(dst_pointee)):
            src = self._load(self._bitcast(src, self._ptr_to(dst_pointee), name="agg_copy_ptr"), name="agg_copy")
        if (
            self._is_int_type(src.type)
            and self._is_literal_struct_type(dst_pointee)
            and self._llvm_types_equivalent(dst_pointee, self._vref_type)
        ):
            src = self._null(self._vref_type)
        if self._is_int_type(dst_pointee) and self._is_pointer_type(src.type):
            return self._ptrtoint(src, dst_pointee)
        if self._is_int_type(src.type) and self._is_pointer_type(dst_pointee):
            return self._inttoptr(src, dst_pointee)
        if self._is_pointer_type(src.type) and src.type != dst_pointee:
            return self._bitcast(src, dst_pointee)
        if (
            hasattr(src.type, "elements")
            and hasattr(dst_pointee, "elements")
            and self._llvm_types_equivalent(src.type, dst_pointee)
        ):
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
        if isinstance(hir_type, (HirRefType, HirCrefType)):
            # ref/cref 可能包裹 callable container；复用 MIR value metadata，避免
            # 绕过 clean callable ABI 后落入已禁止的通用 HirFuncType lowering。
            target_pointer = self._llvm_type_for_mir_var(var)
            target_pointee = getattr(target_pointer, "pointee", None)
        elif isinstance(hir_type, HirUrefType):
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
