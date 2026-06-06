"""LLVM operand, value coercion, and trap helpers."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.class_layout import class_base_field_offset, ordered_class_field_types
from cyc.hir.nodes import HirConstrainedProtocolType, HirPrimitiveType, HirRefType, HirUnresolvedType, HirVrefType, PrimitiveKind
from cyc.mir.ir import MirOperand, MirVar


class LLVMValueCodegenMixin:
    """Shared helpers for mapping MIR operands onto LLVM IR values."""

    def _bind_mir_var(self, var: MirVar, value: ll.Value) -> ll.Value:
        """Bind a MIR variable object to its LLVM value.

        MIR names are human-oriented and may repeat across scopes or CFG
        construction phases. The object binding is authoritative; the string
        binding remains as a compatibility fallback for older lowering code.
        """
        self._mir_var_cache[id(var)] = value
        self._var_cache[var.name] = value
        return value

    def _lookup_mir_var(self, var: MirVar) -> ll.Value:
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
            for arg in func.args:
                if arg.name == clean or arg.name == name:
                    return arg
        raise KeyError(f"Unknown variable during LLVM codegen: {name}")

    def _get_operand(self, op: MirOperand | None) -> ll.Value:
        """Resolve a MIR operand to an LLVM Value."""
        if op is None:
            return ll.Constant(self._int64, 0)

        if op.kind == "var":
            if isinstance(op.value, MirVar):
                return self._lookup_mir_var(op.value)
            if isinstance(op.value, ll.Value):
                return op.value
            raise TypeError(f"Unsupported var operand value: {op.value!r}")

        if op.kind == "const":
            llvm_type = self._llvm_type(op.type) if op.type is not None else None
            if isinstance(llvm_type, ll.VoidType):
                llvm_type = None
            if isinstance(op.value, bool):
                return ll.Constant(llvm_type or self._int1, 1 if op.value else 0)
            if isinstance(op.value, int):
                if isinstance(llvm_type, (ll.FloatType, ll.DoubleType)):
                    return ll.Constant(llvm_type, float(op.value))
                return ll.Constant(llvm_type or self._int64, op.value)
            if isinstance(op.value, float):
                return ll.Constant(llvm_type or self._double, op.value)
            if op.value is None:
                return ll.Constant(llvm_type or self._int64, 0)
            raise TypeError(f"Unsupported const operand value: {op.value!r}")

        raise TypeError(f"Unsupported operand kind: {op.kind}")

    def _make_const(self, value: int | float | bool, hir_type=None) -> ll.Value:
        llvm_type = self._llvm_type(hir_type) if hir_type is not None else None
        if isinstance(llvm_type, ll.VoidType):
            llvm_type = None
        if hasattr(llvm_type, "pointee") and value == 0:
            return ll.Constant(llvm_type, None)
        if isinstance(value, bool):
            return ll.Constant(llvm_type or self._int1, 1 if value else 0)
        if isinstance(value, float):
            return ll.Constant(llvm_type or self._double, value)
        if isinstance(llvm_type, (ll.FloatType, ll.DoubleType)):
            return ll.Constant(llvm_type, float(value))
        return ll.Constant(llvm_type or self._int64, value)

    def _coerce_value_to_type(self, value: ll.Value, target_type: ll.Type) -> ll.Value:
        if value.type == target_type:
            return value
        if isinstance(value.type, ll.VoidType) and not isinstance(target_type, ll.VoidType):
            return ll.Constant(target_type, None) if hasattr(target_type, "pointee") else ll.Constant(target_type, 0)
        if isinstance(value.type, ll.LiteralStructType) and isinstance(target_type, ll.LiteralStructType):
            if str(value.type) == str(target_type):
                return value
        if isinstance(value.type, ll.IntType) and isinstance(target_type, ll.IntType):
            if value.type.width < target_type.width:
                coerced = self._builder.zext(value, target_type)
                if self._is_unsigned(value):
                    self._mark_llvm_unsigned(coerced)
                return coerced
            if value.type.width > target_type.width:
                coerced = self._builder.trunc(value, target_type)
                if self._is_unsigned(value):
                    self._mark_llvm_unsigned(coerced)
                return coerced
        if isinstance(value.type, ll.IntType) and isinstance(target_type, (ll.FloatType, ll.DoubleType)):
            return self._builder.uitofp(value, target_type) if self._is_unsigned(value) else self._builder.sitofp(value, target_type)
        if isinstance(value.type, (ll.FloatType, ll.DoubleType)) and isinstance(target_type, ll.IntType):
            return self._builder.fptoui(value, target_type) if self._is_unsigned(value) else self._builder.fptosi(value, target_type)
        if isinstance(value.type, ll.FloatType) and isinstance(target_type, ll.DoubleType):
            return self._builder.fpext(value, target_type)
        if isinstance(value.type, ll.DoubleType) and isinstance(target_type, ll.FloatType):
            return self._builder.fptrunc(value, target_type)
        if hasattr(value.type, "pointee") and hasattr(target_type, "pointee"):
            return self._builder.bitcast(value, target_type)
        if isinstance(value.type, ll.IntType) and hasattr(target_type, "pointee"):
            return self._builder.inttoptr(value, target_type)
        if hasattr(value.type, "pointee") and isinstance(target_type, ll.IntType):
            return self._builder.ptrtoint(value, target_type)
        if isinstance(value.type, ll.IntType) and isinstance(target_type, ll.LiteralStructType) and str(target_type) == str(self._vref_type):
            return ll.Constant(self._vref_type, None)
        return value

    def _is_nullable_ref_value(self, value: ll.Value) -> bool:
        if not hasattr(value, "type") or not hasattr(value.type, "pointee"):
            return False
        return not isinstance(value, ll.AllocaInstr)

    def _adjust_class_pointer(self, ptr: ll.Value, actual_name: str | None, target_name: str | None) -> ll.Value:
        if not actual_name or not target_name or actual_name == target_name:
            return ptr
        actual_cls = getattr(self, "_hir_class_map", {}).get(actual_name)
        if actual_cls is None or target_name not in getattr(self, "_hir_class_map", {}):
            return ptr
        field_offset = class_base_field_offset(actual_cls, target_name, self._hir_class_map)
        if not field_offset:
            return ptr
        byte_offset = self._class_field_byte_offset(actual_name, field_offset)
        if byte_offset == 0:
            return ptr
        i8_ptr = self._coerce_value_to_type(ptr, ll.PointerType(self._int8))
        return self._builder.gep(i8_ptr, [ll.Constant(self._int64, byte_offset)], name=f"{target_name}_base_ptr")

    def _class_field_byte_offset(self, class_name: str, field_offset: int) -> int:
        cls = getattr(self, "_hir_class_map", {}).get(class_name)
        if cls is None or field_offset <= 0:
            return 0
        field_types = ordered_class_field_types(cls, self._hir_class_map)
        byte_offset = 0
        for field_type in list(field_types.values())[:field_offset]:
            byte_offset += self._abi_sizeof(self._llvm_type(field_type))
        return byte_offset

    def _trap_if_null(self, value: ll.Value, label: str) -> None:
        if self._builder is None or self._builder.block.is_terminated:
            return
        ptr_value = value
        if isinstance(value.type, ll.IntType):
            ptr_value = self._builder.inttoptr(value, ll.PointerType(self._int8), name=f"{label}_ptr")
        elif hasattr(value.type, "pointee") and value.type != ll.PointerType(self._int8):
            ptr_value = self._builder.bitcast(value, ll.PointerType(self._int8), name=f"{label}_ptr")
        elif not hasattr(value.type, "pointee"):
            return

        is_null = self._builder.icmp_unsigned("==", ptr_value, ll.Constant(ptr_value.type, None), name=f"{label}_is_null")
        ok_block = self._builder.append_basic_block(f"{label}_ok")
        trap_block = self._builder.append_basic_block(f"{label}_trap")
        self._builder.cbranch(is_null, trap_block, ok_block)

        self._builder.position_at_end(trap_block)
        panic = self._llvm_module.get_global("cy_panic_null_ref")
        self._builder.call(panic, [])
        self._builder.unreachable()

        self._builder.position_at_end(ok_block)

    def _trap_if_false(self, condition: ll.Value, label: str) -> None:
        if self._builder is None or self._builder.block.is_terminated:
            return
        if not isinstance(condition.type, ll.IntType) or condition.type.width != 1:
            condition = self._builder.icmp_unsigned("!=", condition, ll.Constant(condition.type, 0), name=f"{label}_as_i1")
        ok_block = self._builder.append_basic_block(f"{label}_ok")
        trap_block = self._builder.append_basic_block(f"{label}_trap")
        self._builder.cbranch(condition, ok_block, trap_block)

        self._builder.position_at_end(trap_block)
        panic = self._llvm_module.get_global("cy_panic_null_ref")
        self._builder.call(panic, [])
        self._builder.unreachable()

        self._builder.position_at_end(ok_block)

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
        text = repr(typ)
        for old, new in (("[", "_"), ("]", "_"), (", ", "_"), (" ", ""), ("=", "_"), ("|", "_or_"), (".", "_")):
            text = text.replace(old, new)
        return text

    def _is_unsigned(self, value: ll.Value) -> bool:
        name = getattr(value, "name", "")
        return name in self._unsigned_values or f"%{name}" in self._unsigned_values

    def _mark_unsigned(self, value: ll.Value, hir_type) -> None:
        if not self._is_unsigned_type(hir_type):
            return
        self._mark_llvm_unsigned(value)

    def _mark_llvm_unsigned(self, value: ll.Value) -> None:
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
