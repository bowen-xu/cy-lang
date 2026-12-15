"""LLVM codegen emitters for layout, raw-pointer, and slot-lifecycle opcodes."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Protocol, cast

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.memory_contracts import (
    IRValueLike,
    ir_integer_width,
    ir_pointer_pointee,
    ir_value_type,
    required_dest,
    required_lhs,
    required_rhs,
)
from cyc.codegen.target_layout import target_storage_align, target_storage_size
from cyc.codegen.type_descriptor_codegen import (
    TypeDescriptorCodegenHost,
    emit_type_descriptor_pointer,
    ensure_libc_mem_function,
    ensure_type_desc_invoke_helper,
)
from cyc.eh_abi import EH_IS_ACTIVE_UNWIND_SYMBOL
from cyc.hir.nodes import HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = [
    "PtrPrimitivesCodegenHost",
    "emit_ptr_primitive_instr",
]


class PtrPrimitivesCodegenHost(Protocol):
    """Narrow codegen host contract for layout and raw-pointer opcodes."""

    _int8: object
    _int64: object

    def _get_operand(self, operand: MirOperand) -> IRValueLike: ...
    def _bind_mir_var(self, variable: MirVar, value: object) -> object: ...
    def _get_global(self, name: str) -> object: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _struct_type(self, elements: list[object]) -> object: ...
    def _null(self, typ: object) -> IRValueLike: ...
    def _const_i32(self, value: int) -> IRValueLike: ...
    def _const_i64(self, value: int) -> IRValueLike: ...
    def _is_void_type(self, typ: object) -> bool: ...
    def _is_int_type(self, typ: object) -> bool: ...
    def _is_pointer_type(self, typ: object) -> bool: ...
    def _is_nullable_ref_value(self, value: object) -> bool: ...
    def _trap_if_null(self, pointer: object, label_prefix: str) -> None: ...
    def _llvm_type_for_mir_var(self, variable: MirVar) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _function_arg_types(self, function: object) -> list[object]: ...
    def _gep(self, pointer: object, indices: Iterable[object], *, name: str = "") -> object: ...
    def _ptrtoint(self, value: object, target_type: object, *, name: str = "") -> object: ...
    def _inttoptr(self, value: object, target_type: object, *, name: str = "") -> IRValueLike: ...
    def _bitcast(self, value: object, target_type: object, *, name: str = "") -> IRValueLike: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> IRValueLike: ...
    def _mul(self, left: object, right: object, *, name: str = "") -> IRValueLike: ...
    def _icmp_signed(
        self, operator: str, left: object, right: object, *, name: str = ""
    ) -> IRValueLike: ...
    def _current_function(self) -> object: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _position_at_end(self, block: object) -> None: ...
    def _branch(self, block: object) -> object: ...
    def _cbranch(self, condition: object, true_block: object, false_block: object) -> object: ...
    def _store(self, value: object, pointer: object) -> object: ...
    def _call(self, function: object, args: Iterable[object], *, name: str = "") -> IRValueLike: ...


class _PtrPrimitivesCodegenEmitter(PtrPrimitivesCodegenHost, Protocol):
    """Emit layout and raw-pointer slot instructions within the codegen host hierarchy."""

    def emit_instr(self, instr: MirInstr) -> bool:
        """Dispatch a layout or raw-pointer instruction when matched."""

        if instr.opcode == Opcode.SIZEOF:
            _PtrPrimitivesCodegenEmitter._emit_layout_query(self, instr, is_alignof=False)
            return True
        if instr.opcode == Opcode.ALIGNOF:
            _PtrPrimitivesCodegenEmitter._emit_layout_query(self, instr, is_alignof=True)
            return True
        if instr.opcode == Opcode.TYPE_DESC:
            _PtrPrimitivesCodegenEmitter._emit_type_desc(self, instr)
            return True
        if instr.opcode == Opcode.TYPE_DESC_ENSURE_HELPER:
            _PtrPrimitivesCodegenEmitter._emit_type_desc_ensure_helper(self, instr)
            return True
        if instr.opcode == Opcode.PTR_MEMCPY:
            _PtrPrimitivesCodegenEmitter._emit_ptr_mem_copy(self, instr, fn_name="memcpy")
            return True
        if instr.opcode == Opcode.PTR_MEMMOVE:
            _PtrPrimitivesCodegenEmitter._emit_ptr_mem_copy(self, instr, fn_name="memmove")
            return True
        if instr.opcode == Opcode.EH_IS_ACTIVE_UNWIND:
            _PtrPrimitivesCodegenEmitter._emit_eh_is_active_unwind(self, instr)
            return True
        if instr.opcode == Opcode.RAW_REALLOC:
            _PtrPrimitivesCodegenEmitter._emit_raw_realloc(self, instr)
            return True
        if instr.opcode == Opcode.PTR_ZERO_SLOT:
            _PtrPrimitivesCodegenEmitter._emit_ptr_zero_slot(self, instr)
            return True
        if instr.opcode == Opcode.PTR_DESTROY:
            _PtrPrimitivesCodegenEmitter._emit_ptr_destroy(self, instr)
            return True
        return False

    def _emit_layout_query(self, instr: MirInstr, *, is_alignof: bool) -> None:
        destination = required_dest(instr)
        raw_target = required_rhs(instr).value
        target_hir = raw_target if isinstance(raw_target, HirType) else None
        llvm_target = self._llvm_type_for_callable_storage_abi(target_hir, None)
        if self._is_void_type(llvm_target):
            result: ContainerIRValueLike | IRValueLike = self._const_i64(1 if is_alignof else 0)
        elif is_alignof:
            result = target_storage_align(self, llvm_target)
        else:
            result = target_storage_size(self, llvm_target)
        _ = self._bind_mir_var(destination, result)

    def _emit_type_desc(self, instr: MirInstr) -> None:
        destination = required_dest(instr)
        payload = required_rhs(instr).value
        if not isinstance(payload, Mapping):
            raise TypeError("TYPE_DESC requires metadata mapping")
        payload_map = cast(Mapping[str, object], payload)
        raw_elem = payload_map.get("elem_type")
        elem_type = raw_elem if isinstance(raw_elem, HirType) else None
        raw_abi = payload_map.get("callable_storage_abi")
        storage_abi = raw_abi if isinstance(raw_abi, CallableStorageAbi) else None
        desc_host = cast(TypeDescriptorCodegenHost, cast(object, self))
        pointer = emit_type_descriptor_pointer(
            desc_host,
            elem_type,
            callable_storage_abi=storage_abi,
        )
        _ = self._bind_mir_var(destination, pointer)

    def _emit_type_desc_ensure_helper(self, instr: MirInstr) -> None:
        helper_key = required_rhs(instr).value
        if not isinstance(helper_key, str):
            raise TypeError("TYPE_DESC_ENSURE_HELPER requires string helper key")
        desc_host = cast(TypeDescriptorCodegenHost, cast(object, self))
        _ = ensure_type_desc_invoke_helper(desc_host, helper_key)

    def _emit_ptr_mem_copy(self, instr: MirInstr, *, fn_name: str) -> None:
        dst_val = self._get_operand(required_lhs(instr))
        rhs_val = required_rhs(instr).value
        if not isinstance(rhs_val, tuple):
            raise TypeError(f"{fn_name} expects (src_var, len_var) metadata tuple")
        rhs_items = cast(tuple[object, ...], rhs_val)
        if (
            len(rhs_items) != 2
            or not isinstance(rhs_items[0], MirVar)
            or not isinstance(rhs_items[1], MirVar)
        ):
            raise TypeError(f"{fn_name} expects (src_var, len_var) metadata tuple")
        src_var, len_var = rhs_items[0], rhs_items[1]
        src_val = self._get_operand(MirOperand(kind="var", value=src_var))
        byte_len = self._get_operand(MirOperand(kind="var", value=len_var))
        if ir_integer_width(ir_value_type(byte_len)) != ir_integer_width(self._int64):
            byte_len = self._coerce_value_to_type(byte_len, self._int64)

        i8_ptr = self._ptr_to(self._int8)
        dst_raw = (
            self._inttoptr(dst_val, i8_ptr)
            if self._is_int_type(ir_value_type(dst_val))
            else self._bitcast(dst_val, i8_ptr, name=f"{fn_name}_dst")
        )
        src_raw = (
            self._inttoptr(src_val, i8_ptr)
            if self._is_int_type(ir_value_type(src_val))
            else self._bitcast(src_val, i8_ptr, name=f"{fn_name}_src")
        )
        func = self._current_function()
        copy_blk = self._append_basic_block(func, f"{fn_name}_run")
        done_blk = self._append_basic_block(func, f"{fn_name}_done")
        positive = self._icmp_signed(">", byte_len, self._const_i64(0), name=f"{fn_name}_pos")
        _ = self._cbranch(positive, copy_blk, done_blk)

        self._position_at_end(copy_blk)
        desc_host = cast(TypeDescriptorCodegenHost, cast(object, self))
        mem_fn = ensure_libc_mem_function(desc_host, fn_name)
        _ = self._call(mem_fn, [dst_raw, src_raw, byte_len])
        _ = self._branch(done_blk)
        self._position_at_end(done_blk)

    def _emit_eh_is_active_unwind(self, instr: MirInstr) -> None:
        destination = required_dest(instr)
        flag = self._call(
            self._get_global(EH_IS_ACTIVE_UNWIND_SYMBOL),
            [],
            name="eh_unwind_raw",
        )
        active = self._icmp_signed("!=", flag, self._const_i64(0), name="eh_unwind_active")
        _ = self._bind_mir_var(destination, active)

    def _emit_raw_realloc(self, instr: MirInstr) -> None:
        destination = required_dest(instr)
        pointer = self._get_operand(required_lhs(instr))
        pointer_type = ir_value_type(pointer)
        i8_ptr = self._ptr_to(self._int8)
        if self._is_int_type(pointer_type):
            raw_input = self._inttoptr(pointer, i8_ptr)
        elif self._is_pointer_type(pointer_type):
            raw_input = self._bitcast(
                pointer,
                i8_ptr,
                name=f"{destination.name.strip('%')}_in",
            )
        else:
            raise TypeError(f"RAW_REALLOC requires pointer, got {pointer_type}")

        payload = required_rhs(instr).value
        if not isinstance(payload, Mapping):
            raise TypeError("RAW_REALLOC requires metadata mapping")
        payload_map = cast(Mapping[str, object], payload)
        count_var = payload_map.get("count")
        if not isinstance(count_var, MirVar):
            raise TypeError("RAW_REALLOC metadata requires 'count' MirVar")
        count = self._get_operand(MirOperand(kind="var", value=count_var))
        count_type = ir_value_type(count)
        if not self._is_int_type(count_type):
            raise TypeError(f"realloc count must be integer, got {count_type}")
        if ir_integer_width(count_type) != ir_integer_width(self._int64):
            count = self._coerce_value_to_type(count, self._int64)

        raw_elem = payload_map.get("elem_type")
        elem_type = raw_elem if isinstance(raw_elem, HirType) else None
        result_type = self._llvm_type_for_mir_var(destination)
        llvm_elem_type = (
            ir_pointer_pointee(result_type)
            if self._is_pointer_type(result_type)
            else self._llvm_type_for_callable_storage_abi(elem_type, None)
        )
        if self._is_void_type(llvm_elem_type):
            llvm_elem_type = self._int8

        elem_size = target_storage_size(self, llvm_elem_type)
        byte_count = self._mul(
            elem_size,
            count,
            name=f"{destination.name.strip('%')}_bytes",
        )
        raw_output = self._call(
            self._get_global("realloc"),
            [raw_input, byte_count],
            name=f"{destination.name.strip('%')}_raw",
        )
        result = self._bitcast(
            raw_output,
            result_type,
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(destination, result)

    def _emit_ptr_zero_slot(self, instr: MirInstr) -> None:
        pointer = self._get_operand(required_lhs(instr))
        pointer_type = ir_value_type(pointer)
        raw_elem = required_rhs(instr).value
        elem_hir = raw_elem if isinstance(raw_elem, HirType) else None
        elem_llvm = self._llvm_type_for_callable_storage_abi(elem_hir, None)
        if self._is_void_type(elem_llvm):
            if self._is_int_type(pointer_type) or self._is_nullable_ref_value(pointer):
                self._trap_if_null(pointer, "null_ptr_init")
            return
        slot_ptr_type = self._ptr_to(elem_llvm)
        if self._is_int_type(pointer_type):
            self._trap_if_null(pointer, "null_ptr_init")
            typed_ptr = self._inttoptr(pointer, slot_ptr_type)
        else:
            if self._is_nullable_ref_value(pointer):
                self._trap_if_null(pointer, "null_ptr_init")
            typed_ptr = (
                pointer
                if pointer_type == slot_ptr_type
                else self._bitcast(pointer, slot_ptr_type, name="ptr_zero_slot")
            )
        _ = self._store(self._null(elem_llvm), typed_ptr)

    def _emit_ptr_destroy(self, instr: MirInstr) -> None:
        pointer = self._get_operand(required_lhs(instr))
        pointer_type = ir_value_type(pointer)
        if self._is_int_type(pointer_type) or self._is_nullable_ref_value(pointer):
            self._trap_if_null(pointer, "null_ptr_destroy")

        payload = required_rhs(instr).value
        if not isinstance(payload, Mapping):
            raise TypeError("PTR_DESTROY requires metadata mapping")
        payload_map = cast(Mapping[str, object], payload)
        raw_elem = payload_map.get("elem_type")
        if not isinstance(raw_elem, HirType):
            return
        raw_abi = payload_map.get("callable_storage_abi")
        storage_abi = raw_abi if isinstance(raw_abi, CallableStorageAbi) else None
        callable_abi = (
            "clean" if storage_abi is not None and storage_abi.kind == "callable" else None
        )

        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        dtor = cleanup_host._cleanup_fn_for_type(
            raw_elem,
            callable_abi=callable_abi,
            callable_storage_abi=storage_abi,
        )
        if dtor is None:
            return
        arg_types = self._function_arg_types(dtor)
        target_ptr_type = arg_types[0]
        if self._is_int_type(pointer_type):
            dtor_arg: object = self._inttoptr(pointer, target_ptr_type)
        elif pointer_type != target_ptr_type:
            dtor_arg = self._bitcast(
                pointer,
                target_ptr_type,
                name="ptr_destroy_arg",
            )
        else:
            dtor_arg = pointer
        cleanup_host._call_cleanup(dtor, [dtor_arg])


def emit_ptr_primitive_instr(
    host: PtrPrimitivesCodegenHost,
    instr: MirInstr,
) -> bool:
    """Emit code for layout and raw-pointer slot opcodes when matched."""

    return _PtrPrimitivesCodegenEmitter.emit_instr(
        cast(_PtrPrimitivesCodegenEmitter, host),
        instr,
    )
