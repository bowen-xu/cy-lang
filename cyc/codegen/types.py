"""LLVM type, operand, and value coercion helpers."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirUrefType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.mir.ir import MirOperand, MirVar


class LLVMTypeCodegenMixin:
    """Shared helpers for mapping Cy/HIR values onto LLVM IR values."""

    def _get_operand(self, op: MirOperand | None) -> ll.Value:
        """Resolve a MIR operand to an LLVM Value."""
        if op is None:
            return ll.Constant(self._int64, 0)

        if op.kind == "var":
            if isinstance(op.value, MirVar):
                name = op.value.name
                if name in self._var_cache:
                    return self._var_cache[name]
                clean = name.lstrip("%")
                if clean in self._var_cache:
                    return self._var_cache[clean]
                if f"%{clean}" in self._var_cache:
                    return self._var_cache[f"%{clean}"]
                for func in self._func_cache.values():
                    for arg in func.args:
                        if arg.name == clean or arg.name == name:
                            return arg
                raise KeyError(f"Unknown variable during LLVM codegen: {name}")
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
        if isinstance(typ, HirUnresolvedType):
            return typ.name
        if isinstance(typ, HirRefType):
            return self._type_name(typ.inner)
        if isinstance(typ, HirVrefType):
            return self._type_name(typ.inner)
        return None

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

    def _llvm_type(self, hir_type) -> ll.Type:
        """Map HIR type to LLVM type."""
        if hir_type is None:
            return self._int64
        if isinstance(hir_type, HirPrimitiveType):
            kind = hir_type.kind
            if kind in (PrimitiveKind.INT64, PrimitiveKind.UINT64):
                return self._int64
            if kind in (PrimitiveKind.INT32, PrimitiveKind.UINT32):
                return self._int32
            if kind in (PrimitiveKind.INT16, PrimitiveKind.UINT16):
                return ll.IntType(16)
            if kind in (PrimitiveKind.INT8, PrimitiveKind.UINT8):
                return self._int8
            if kind == PrimitiveKind.BOOL:
                return self._int1
            if kind == PrimitiveKind.FLOAT32:
                return ll.FloatType()
            if kind == PrimitiveKind.FLOAT64:
                return self._double
            if kind == PrimitiveKind.STR:
                return self._str_type
            if kind == PrimitiveKind.NONETYPE:
                return self._void
        if isinstance(hir_type, (HirRefType, HirCrefType)):
            inner = self._llvm_type(hir_type.inner)
            if isinstance(inner, ll.VoidType):
                inner = self._int8
            return ll.PointerType(inner)
        if isinstance(hir_type, HirUrefType):
            return ll.PointerType(self._int8)
        if isinstance(hir_type, HirVrefType):
            return self._vref_type
        if isinstance(hir_type, HirListType):
            return ll.PointerType(self._int8)
        if isinstance(hir_type, (HirDictType, HirSetType)):
            return ll.PointerType(self._int8)
        if isinstance(hir_type, HirConstType):
            return self._llvm_type(hir_type.inner)
        if isinstance(hir_type, HirFuncType):
            return ll.PointerType(self._int8)
        if isinstance(hir_type, HirTupleType):
            elem_types = [self._llvm_type(t) for t in hir_type.elements]
            return ll.LiteralStructType(elem_types or [self._int64])
        if isinstance(hir_type, (HirUnionType, HirVariantType)):
            return self._llvm_variant_type(hir_type)
        if isinstance(hir_type, HirArrayType):
            size = hir_type.size
            if size == "..." or size is None:
                raise TypeError(f"Cannot lower array type without concrete size: {hir_type}")
            if hasattr(size, "value"):
                size = size.value
            return ll.ArrayType(self._llvm_type(hir_type.inner), int(size))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in self._class_types:
            return self._class_types[hir_type.name]
        return self._int64

    def _abi_sizeof(self, typ: ll.Type) -> int:
        if isinstance(typ, ll.IntType):
            return max(1, (typ.width + 7) // 8)
        if isinstance(typ, ll.FloatType):
            return 4
        if isinstance(typ, ll.DoubleType):
            return 8
        if hasattr(typ, "pointee"):
            return 8
        if isinstance(typ, ll.ArrayType):
            return self._abi_sizeof(typ.element) * typ.count
        if isinstance(typ, ll.LiteralStructType):
            return sum(self._abi_sizeof(elem) for elem in typ.elements)
        return 8
