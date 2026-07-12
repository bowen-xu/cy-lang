"""LLVM operand, value coercion, and trap helpers."""

from __future__ import annotations

from cyc.hir.class_layout import class_base_field_offset, ordered_class_field_types
from cyc.hir.nodes import HirConstrainedProtocolType, HirPrimitiveType, HirRefType, HirUnresolvedType, HirVrefType, PrimitiveKind
from cyc.hir.type_identity import semantic_type_spelling
from cyc.mir.ir import MirOperand, MirVar


class LLVMValueCodegenMixin:
    """Shared helpers for mapping MIR operands onto LLVM IR values."""

    def _bind_mir_var(self, var: MirVar, value):
        """Bind a MIR variable object to its LLVM value.

        MIR names are human-oriented and may repeat across scopes or CFG
        construction phases. The object binding is authoritative; the string
        binding remains as a compatibility fallback for older lowering code.
        """
        self._mir_var_cache[id(var)] = value
        self._var_cache[var.name] = value
        return value

    def _lookup_mir_var(self, var: MirVar):
        cached = self._mir_var_cache.get(id(var))
        if cached is not None:
            return cached

        name = var.name
        if name in self._var_cache:
            return self._var_cache[name]
        clean = name.lstrip("%")
        if clean in self._var_cache:
            return self._var_cache[clean]
        prefixed = f"%{clean}"
        if prefixed in self._var_cache:
            return self._var_cache[prefixed]
        for func in self._func_cache.values():
            for arg in self._function_args(func):
                if arg.name == clean or arg.name == name:
                    return arg
        raise KeyError(f"Unknown variable during LLVM codegen: {name}")

    def _get_operand(self, op: MirOperand | None):
        """Resolve a MIR operand to an LLVM Value."""
        if op is None:
            return self._const_i64(0)

        if op.kind == "var":
            if isinstance(op.value, MirVar):
                return self._lookup_mir_var(op.value)
            if self._is_llvm_value(op.value):
                return op.value
            raise TypeError(f"Unsupported var operand value: {op.value!r}")

        if op.kind == "const":
            llvm_type = self._llvm_type(op.type) if op.type is not None else None
            if self._is_void_type(llvm_type):
                llvm_type = None
            if isinstance(op.value, bool):
                return self._const(llvm_type or self._int1, 1 if op.value else 0)
            if isinstance(op.value, int):
                if self._is_float_type(llvm_type):
                    return self._const(llvm_type, float(op.value))
                return self._const(llvm_type or self._int64, op.value)
            if isinstance(op.value, float):
                return self._const(llvm_type or self._double, op.value)
            if op.value is None:
                return self._const(llvm_type or self._int64, 0)
            raise TypeError(f"Unsupported const operand value: {op.value!r}")

        raise TypeError(f"Unsupported operand kind: {op.kind}")

    def _make_const(self, value: int | float | bool, hir_type=None):
        llvm_type = self._llvm_type(hir_type) if hir_type is not None else None
        if self._is_void_type(llvm_type):
            llvm_type = None
        if hasattr(llvm_type, "pointee") and value == 0:
            return self._null(llvm_type)
        if isinstance(value, bool):
            return self._const(llvm_type or self._int1, 1 if value else 0)
        if isinstance(value, float):
            return self._const(llvm_type or self._double, value)
        if self._is_float_type(llvm_type):
            return self._const(llvm_type, float(value))
        return self._const(llvm_type or self._int64, value)

    def _const_i64(self, value: int):
        return self._const(self._int64, int(value))

    def _const_i32(self, value: int):
        return self._const(self._int32, int(value))

    def _const_i1(self, value: bool | int):
        return self._const(self._int1, 1 if bool(value) else 0)

    def _null(self, typ):
        return self._const(typ, None)

    def _is_null_constant(self, value) -> bool:
        return self._is_constant_value(value) and value.constant is None

    def _zero_llvm_constant(self, typ):
        if self._is_literal_struct_type(typ) or self._is_array_type(typ):
            return self._null(typ)
        if hasattr(typ, "pointee"):
            return self._null(typ)
        if self._is_float_type(typ):
            return self._const(typ, 0.0)
        return self._const(typ, 0)

    def _zero_constant_for_type(self, hir_type):
        llvm_type = self._llvm_type(hir_type) if hir_type is not None else self._int64
        return self._zero_llvm_constant(llvm_type)

    def _coerce_value_to_type(self, value, target_type, *, target_unsigned: bool = False):
        if value.type == target_type:
            return value
        if self._is_void_type(value.type) and not self._is_void_type(target_type):
            return self._null(target_type) if hasattr(target_type, "pointee") else self._const(target_type, 0)
        if self._is_literal_struct_type(value.type) and self._is_literal_struct_type(target_type):
            if self._llvm_types_equivalent(value.type, target_type):
                return value
        if (
            self._is_literal_struct_type(value.type)
            and hasattr(target_type, "pointee")
            and self._llvm_types_equivalent(value.type, target_type.pointee)
        ):
            slot = self._alloca(target_type.pointee, name="by_value_arg")
            self._store(value, slot)
            return slot
        if (
            hasattr(value.type, "pointee")
            and (self._is_array_type(target_type) or self._is_literal_struct_type(target_type))
            and self._llvm_types_equivalent(value.type.pointee, target_type)
        ):
            return self._load(value, name="by_value_arg")
        source_unsigned = self._is_unsigned(value)
        primitive_conversion = self._emit_inline_primitive_conversion(
            value,
            target_type,
            source_unsigned=source_unsigned,
            target_unsigned=target_unsigned,
        )
        if primitive_conversion is not None:
            if target_unsigned or (
                source_unsigned
                and self._is_int_type(value.type)
                and self._is_int_type(target_type)
            ):
                self._mark_llvm_unsigned(primitive_conversion)
            return primitive_conversion
        if hasattr(value.type, "pointee") and hasattr(target_type, "pointee"):
            return self._bitcast(value, target_type)
        if self._is_int_type(value.type) and hasattr(target_type, "pointee"):
            return self._inttoptr(value, target_type)
        if hasattr(value.type, "pointee") and self._is_int_type(target_type):
            return self._ptrtoint(value, target_type)
        if (
            self._is_int_type(value.type)
            and self._is_literal_struct_type(target_type)
            and self._llvm_types_equivalent(target_type, self._vref_type)
        ):
            return self._null(self._vref_type)
        return value

    def _is_nullable_ref_value(self, value) -> bool:
        if not hasattr(value, "type") or not hasattr(value.type, "pointee"):
            return False
        return not self._is_alloca_value(value)

    def _adjust_class_pointer(self, ptr, actual_name: str | None, target_name: str | None):
        byte_offset = self._class_pointer_adjustment_byte_offset(
            actual_name,
            target_name,
        )
        if byte_offset == 0:
            return ptr
        i8_ptr = self._coerce_value_to_type(ptr, self._ptr_to(self._int8))
        return self._gep(i8_ptr, [self._const_i64(byte_offset)], name=f"{target_name}_base_ptr")

    def _class_pointer_adjustment_byte_offset(
        self,
        actual_name: str | None,
        target_name: str | None,
    ) -> int:
        """返回显式 base-view byte offset；零表示无需调整。"""

        if not actual_name or not target_name or actual_name == target_name:
            return 0
        actual_cls = getattr(self, "_hir_class_map", {}).get(actual_name)
        if actual_cls is None or target_name not in getattr(self, "_hir_class_map", {}):
            return 0
        field_offset = class_base_field_offset(actual_cls, target_name, self._hir_class_map)
        if not field_offset:
            return 0
        return self._class_field_byte_offset(actual_name, field_offset)

    def _class_field_byte_offset(self, class_name: str, field_offset: int) -> int:
        cls = getattr(self, "_hir_class_map", {}).get(class_name)
        if cls is None or field_offset <= 0:
            return 0
        field_types = ordered_class_field_types(cls, self._hir_class_map)
        byte_offset = 0
        for field_name, field_type in list(field_types.items())[:field_offset]:
            byte_offset += self._abi_sizeof(self._llvm_class_field_type(cls, field_name, field_type))
        return byte_offset

    def _trap_if_null(self, value, label: str) -> None:
        if self._builder is None or self._block_is_terminated():
            return
        ptr_value = value
        i8_ptr_type = self._ptr_to(self._int8)
        if self._is_int_type(value.type):
            ptr_value = self._inttoptr(value, i8_ptr_type, name=f"{label}_ptr")
        elif hasattr(value.type, "pointee") and value.type != i8_ptr_type:
            ptr_value = self._bitcast(value, i8_ptr_type, name=f"{label}_ptr")
        elif not hasattr(value.type, "pointee"):
            return

        is_null = self._icmp_unsigned("==", ptr_value, self._null(ptr_value.type), name=f"{label}_is_null")
        ok_block = self._append_basic_block(self._current_function(), f"{label}_ok")
        trap_block = self._append_basic_block(self._current_function(), f"{label}_trap")
        self._cbranch(is_null, trap_block, ok_block)

        self._position_at_end(trap_block)
        panic = self._get_global("cy_panic_null_ref")
        self._call(panic, [])
        self._unreachable()

        self._position_at_end(ok_block)

    def _trap_if_false(self, condition, label: str) -> None:
        if self._builder is None or self._block_is_terminated():
            return
        if not self._is_int_type(condition.type) or condition.type.width != 1:
            condition = self._icmp_unsigned("!=", condition, self._const(condition.type, 0), name=f"{label}_as_i1")
        ok_block = self._append_basic_block(self._current_function(), f"{label}_ok")
        trap_block = self._append_basic_block(self._current_function(), f"{label}_trap")
        self._cbranch(condition, ok_block, trap_block)

        self._position_at_end(trap_block)
        panic = self._get_global("cy_panic_null_ref")
        self._call(panic, [])
        self._unreachable()

        self._position_at_end(ok_block)

    def _type_name(self, typ) -> str | None:
        if isinstance(typ, HirConstrainedProtocolType):
            return self._protocol_runtime_key(typ)
        if isinstance(typ, HirUnresolvedType):
            return typ.name
        if isinstance(typ, HirRefType):
            return self._type_name(typ.inner)
        if isinstance(typ, HirVrefType):
            return self._type_name(typ.inner)
        return None

    def _protocol_runtime_key(self, protocol_type: HirConstrainedProtocolType) -> str:
        parts = [
            f"{name}_{self._protocol_type_key(typ)}"
            for name, typ in sorted(protocol_type.associated_types.items())
        ]
        return protocol_type.name + "__" + "__".join(parts)

    def _protocol_type_key(self, typ) -> str:
        text = semantic_type_spelling(typ)
        for old, new in (
            ("[", "_"),
            ("]", "_"),
            (", ", "_"),
            (" ", ""),
            ("=", "_"),
            ("|", "_or_"),
            (".", "_"),
        ):
            text = text.replace(old, new)
        return text

    def _is_unsigned(self, value) -> bool:
        name = getattr(value, "name", "")
        return name in self._unsigned_values or f"%{name}" in self._unsigned_values

    def _mark_unsigned(self, value, hir_type) -> None:
        if not self._is_unsigned_type(hir_type):
            return
        self._mark_llvm_unsigned(value)

    def _mark_llvm_unsigned(self, value) -> None:
        name = getattr(value, "name", "")
        if name:
            self._unsigned_values.add(name)
            self._unsigned_values.add(f"%{name}")

    def _is_unsigned_type(self, hir_type) -> bool:
        return isinstance(hir_type, HirPrimitiveType) and hir_type.kind in (
            PrimitiveKind.UINT8,
            PrimitiveKind.UINT16,
            PrimitiveKind.UINT32,
            PrimitiveKind.UINT64,
        )
