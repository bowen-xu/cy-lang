"""LLVM lowering helpers for memory and pointer MIR opcodes."""

from __future__ import annotations

import sys

import llvmlite.ir as ll

from cyc.hir.nodes import HirRefType
from cyc.mir.ir import Opcode


class MemoryCodegenMixin:
    """Emit alloca/load/store and pointer address arithmetic instructions."""

    _MEMORY_OPS = {
        Opcode.ALLOCA,
        Opcode.CAPTURE_CELL_NEW,
        Opcode.CAPTURE_CELL_RETAIN,
        Opcode.CAPTURE_CELL_FREE,
        Opcode.STORE,
        Opcode.LOAD,
        Opcode.PTR_ADD,
        Opcode.PTR_DIFF,
        Opcode.GEP,
    }

    def _emit_memory_instr(self, instr) -> bool:
        if instr.opcode not in self._MEMORY_OPS:
            return False
        if instr.opcode == Opcode.ALLOCA:
            self._emit_alloca(instr)
        elif instr.opcode == Opcode.CAPTURE_CELL_NEW:
            self._emit_capture_cell_new(instr)
        elif instr.opcode == Opcode.CAPTURE_CELL_RETAIN:
            self._emit_capture_cell_retain(instr)
        elif instr.opcode == Opcode.CAPTURE_CELL_FREE:
            self._emit_capture_cell_free(instr)
        elif instr.opcode == Opcode.STORE:
            self._emit_store(instr)
        elif instr.opcode == Opcode.LOAD:
            self._emit_load(instr)
        elif instr.opcode == Opcode.PTR_ADD:
            self._emit_ptr_add(instr)
        elif instr.opcode == Opcode.PTR_DIFF:
            self._emit_ptr_diff(instr)
        elif instr.opcode == Opcode.GEP:
            self._emit_gep(instr)
        return True

    def _emit_alloca(self, instr) -> None:
        var_name = instr.dest.name.strip("%")
        alloc_type = self._int64
        if hasattr(instr.dest, "type_hint") and instr.dest.type_hint:
            cls_name = instr.dest.type_hint
            if cls_name in self._class_types:
                alloc_type = self._class_types[cls_name]
        elif instr.dest.type is not None:
            alloc_type = self._llvm_type(instr.dest.type)
        result = self._builder.alloca(alloc_type, name=var_name)
        self._bind_mir_var(instr.dest, result)
        self._mark_unsigned(result, instr.dest.type)

    def _emit_capture_cell_new(self, instr) -> None:
        cell_type = instr.rhs.value.get("type") if instr.rhs and isinstance(instr.rhs.value, dict) else instr.dest.type
        llvm_type = self._llvm_type(cell_type)
        storage_type = self._capture_cell_storage_type(llvm_type)
        size = self._abi_sizeof(storage_type)
        raw = self._builder.call(
            self._llvm_module.get_global("cy_alloc"),
            [ll.Constant(self._int64, size), ll.Constant(self._int64, 8)],
            name=instr.dest.name.strip("%"),
        )
        storage = self._builder.bitcast(raw, ll.PointerType(storage_type), name=f"{instr.dest.name.strip('%')}_cell")
        zero = ll.Constant(self._int32, 0)
        refcount_slot = self._builder.gep(storage, [zero, ll.Constant(self._int32, 0)], name="capture_cell_refcount")
        self._builder.store(ll.Constant(self._int64, 1), refcount_slot)
        value_slot = self._builder.gep(storage, [zero, ll.Constant(self._int32, 1)], name=f"{instr.dest.name.strip('%')}_value")
        self._bind_mir_var(instr.dest, value_slot)

    def _emit_capture_cell_retain(self, instr) -> None:
        cell = self._get_operand(instr.lhs)
        self._emit_capture_cell_refcount_delta(cell, 1, "capture_cell_retain")

    def _emit_capture_cell_free(self, instr) -> None:
        cell = self._get_operand(instr.lhs)
        self._emit_capture_cell_refcount_delta(cell, -1, "capture_cell_free")

    def _capture_cell_storage_type(self, value_type: ll.Type) -> ll.Type:
        return ll.LiteralStructType([self._int64, value_type])

    def _capture_cell_storage_from_value_ptr(self, value_ptr: ll.Value, name: str) -> ll.Value:
        value_type = value_ptr.type.pointee
        storage_type = self._capture_cell_storage_type(value_type)
        storage_ptr_type = ll.PointerType(storage_type)
        value_addr = self._builder.ptrtoint(value_ptr, self._int64, name=f"{name}_value_addr")
        header_size = self._abi_sizeof(self._int64)
        storage_addr = self._builder.sub(value_addr, ll.Constant(self._int64, header_size), name=f"{name}_storage_addr")
        return self._builder.inttoptr(storage_addr, storage_ptr_type, name=f"{name}_storage")

    def _emit_capture_cell_refcount_delta(self, value_ptr: ll.Value, delta: int, name: str) -> None:
        if not hasattr(value_ptr, "type") or not hasattr(value_ptr.type, "pointee"):
            raise TypeError(f"capture cell refcount expects pointer value, got {getattr(value_ptr, 'type', None)}")
        storage = self._capture_cell_storage_from_value_ptr(value_ptr, name)
        zero = ll.Constant(self._int32, 0)
        refcount_slot = self._builder.gep(storage, [zero, ll.Constant(self._int32, 0)], name=f"{name}_refcount_ptr")
        current_count = self._builder.load(refcount_slot, name=f"{name}_refcount")
        next_count = self._builder.add(current_count, ll.Constant(self._int64, delta), name=f"{name}_next_refcount")
        self._builder.store(next_count, refcount_slot)
        if delta >= 0:
            return
        should_free = self._builder.icmp_unsigned("==", next_count, ll.Constant(self._int64, 0), name=f"{name}_should_dealloc")
        current = self._builder.block
        dealloc_block = current.function.append_basic_block(f"{name}_dealloc")
        done = current.function.append_basic_block(f"{name}_done")
        self._builder.cbranch(should_free, dealloc_block, done)
        self._builder.position_at_end(dealloc_block)
        raw = self._builder.bitcast(storage, ll.PointerType(self._int8), name=f"{name}_raw")
        self._builder.call(self._llvm_module.get_global("cy_dealloc"), [raw])
        self._builder.branch(done)
        self._builder.position_at_end(done)

    def _emit_store(self, instr) -> None:
        src = self._get_operand(instr.lhs)
        dst = self._get_operand(instr.rhs)
        if isinstance(dst, ll.Value) and isinstance(dst.type, ll.IntType):
            self._trap_if_null(dst, "null_ref_store")
            dst = self._builder.inttoptr(dst, ll.PointerType(self._int64))
        elif self._is_nullable_ref_value(dst):
            self._trap_if_null(dst, "null_ref_store")

        if isinstance(src, ll.Value) and isinstance(dst, ll.Value):
            if hasattr(dst, "type") and hasattr(dst.type, "pointee"):
                src = self._coerce_store_value(src, dst.type.pointee)
            self._builder.store(src, dst)
        else:
            self._builder.store(src, dst)

    def _coerce_store_value(self, src: ll.Value, dst_pointee: ll.Type) -> ll.Value:
        if hasattr(src.type, "pointee") and str(src.type.pointee) == str(dst_pointee):
            src = self._builder.load(src, name="agg_copy")
        if isinstance(src.type, ll.IntType) and isinstance(dst_pointee, ll.LiteralStructType) and str(dst_pointee) == str(self._vref_type):
            src = ll.Constant(self._vref_type, None)
        if isinstance(dst_pointee, ll.IntType) and hasattr(src.type, "pointee"):
            return self._builder.ptrtoint(src, dst_pointee)
        if isinstance(src.type, ll.IntType) and hasattr(dst_pointee, "pointee"):
            return self._builder.inttoptr(src, dst_pointee)
        if hasattr(src.type, "pointee") and src.type != dst_pointee:
            return self._builder.bitcast(src, dst_pointee)
        if hasattr(src.type, "elements") and hasattr(dst_pointee, "elements") and str(src.type) == str(dst_pointee):
            return src
        if src.type != dst_pointee:
            return self._coerce_value_to_type(src, dst_pointee)
        return src

    def _emit_load(self, instr) -> None:
        ptr = self._get_operand(instr.lhs)
        if isinstance(ptr.type, ll.IntType):
            self._trap_if_null(ptr, "null_ref_load")
            ptr = self._builder.inttoptr(ptr, ll.PointerType(self._int64))
        elif self._is_nullable_ref_value(ptr):
            self._trap_if_null(ptr, "null_ref_load")
        if isinstance(ptr, ll.AllocaInstr) or hasattr(ptr, "type") and hasattr(ptr.type, "pointee"):
            result = self._builder.load(ptr, name=instr.dest.name.strip("%"))
            self._mark_unsigned(result, instr.dest.type)
        elif hasattr(ptr, "type"):
            raise TypeError(f"Cannot load from non-pointer value {ptr} of type {ptr.type}")
        else:
            raise TypeError(f"Cannot load from operand without LLVM type: {ptr}")
        self._bind_mir_var(instr.dest, result)

    def _emit_ptr_add(self, instr) -> None:
        ptr = self._get_operand(instr.lhs)
        offset = self._get_operand(instr.rhs)
        if isinstance(ptr.type, ll.IntType):
            self._trap_if_null(ptr, "null_ref_ptradd")
            inner_type = self._llvm_type(instr.dest.type.inner) if isinstance(instr.dest.type, HirRefType) else self._int64
            ptr = self._builder.inttoptr(ptr, ll.PointerType(inner_type))
        elif self._is_nullable_ref_value(ptr):
            self._trap_if_null(ptr, "null_ref_ptradd")
        if not hasattr(ptr.type, "pointee"):
            raise TypeError(f"PTR_ADD requires pointer, got {ptr.type}")
        if not isinstance(offset.type, ll.IntType):
            raise TypeError(f"PTR_ADD offset must be integer, got {offset.type}")
        if offset.type.width != self._int64.width:
            offset = self._coerce_value_to_type(offset, self._int64)
        result = self._builder.gep(ptr, [offset], name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, result)

    def _emit_ptr_diff(self, instr) -> None:
        left = self._get_operand(instr.lhs)
        right = self._get_operand(instr.rhs)
        if not hasattr(left.type, "pointee") or not hasattr(right.type, "pointee"):
            raise TypeError(f"PTR_DIFF requires pointers, got {left.type} and {right.type}")
        self._trap_if_null(left, "null_ref_ptrdiff_left")
        self._trap_if_null(right, "null_ref_ptrdiff_right")
        left_addr = self._builder.ptrtoint(left, self._int64, name=f"{instr.dest.name.strip('%')}_left_addr")
        right_addr = self._builder.ptrtoint(right, self._int64, name=f"{instr.dest.name.strip('%')}_right_addr")
        byte_diff = self._builder.sub(left_addr, right_addr, name=f"{instr.dest.name.strip('%')}_byte_diff")
        elem_size = self._abi_sizeof(left.type.pointee)
        result = self._builder.sdiv(byte_diff, ll.Constant(self._int64, elem_size), name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, result)

    def _emit_gep(self, instr) -> None:
        ptr = self._get_operand(instr.lhs)
        idx_value = instr.rhs.value if instr.rhs else 0
        if instr.rhs and instr.rhs.kind == "var":
            idx = self._get_operand(instr.rhs)
            if isinstance(idx.type, ll.IntType) and idx.type.width != self._int32.width:
                idx = self._coerce_value_to_type(idx, self._int32)
        else:
            idx = ll.Constant(self._int32, idx_value)
        try:
            result = self._builder.gep(ptr, [ll.Constant(self._int32, 0), idx], name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, result)
        except Exception:
            print(f"GEP ERROR: ptr={ptr}, ptr.type={ptr.type if hasattr(ptr,'type') else 'N/A'}", file=sys.stderr)
            print(f"  lhs={instr.lhs}", file=sys.stderr)
            print(f"  cache keys: {list(self._var_cache.keys())}", file=sys.stderr)
            raise
