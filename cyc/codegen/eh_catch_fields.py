"""Emit catch enter/exit, payload field loads, and exception-state stores."""

from __future__ import annotations

import hashlib
from typing import cast

from cyc.codegen.eh_codegen_contracts import (
    EHIRValueLike,
    ir_pointer_pointee,
    ir_value_type,
    mir_var_type,
)
from cyc.codegen.eh_codegen_host import EHCodegenHost
from cyc.eh_abi import (
    EH_BEGIN_CATCH_SYMBOL,
    EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL,
    EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL,
    EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL,
    EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL,
    EH_END_CATCH_SYMBOL,
)
from cyc.mir.eh import (
    MirBeginCatchInstr,
    MirBuildStrValueInstr,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirEndCatchInstr,
    MirReportUnraisableInstr,
    exception_slot,
    exception_slot_dest,
    exception_slot_source,
)
from cyc.mir.exception_abi import EXCEPTION_OBJECT_FIELDS
from cyc.mir.ir import MirInstr, Opcode

__all__: list[str] = ["EHCatchFieldAccessMixin"]

_UNRAISABLE_REPORT_HELPER_SYMBOL = "__cy_report_unraisable_exception"


class EHCatchFieldAccessMixin:
    """Handle caught exception lifetime, field loads, and compatible state mapping."""

    def _translate_eh_instr(self: EHCodegenHost, instruction: object) -> bool:
        if (
            isinstance(instruction, MirInstr)
            and instruction.opcode is Opcode.EH_SLOT_STORE
        ):
            _ = self._store(
                self._lookup_mir_var(exception_slot_source(instruction)),
                self._exception_slots[exception_slot(instruction)],
            )
            return True
        if (
            isinstance(instruction, MirInstr)
            and instruction.opcode is Opcode.EH_SLOT_LOAD
        ):
            dest = exception_slot_dest(instruction)
            value = self._load(
                self._exception_slots[exception_slot(instruction)],
                name=dest.name.strip("%"),
            )
            _ = self._bind_mir_var(dest, value)
            return True
        if isinstance(instruction, MirBeginCatchInstr):
            landing_value = self._lookup_mir_var(instruction.landing_pad)
            caught = self._emit_begin_catch(landing_value)
            if instruction.dest is not None:
                _ = self._bind_mir_var(instruction.dest, caught)
            return True
        if isinstance(instruction, MirCaughtExceptionFieldInstr):
            caught_exception = self._lookup_mir_var(instruction.caught_exception)
            field = self._emit_caught_exception_field(
                caught_exception,
                instruction.field,
                instruction.dest.name.strip("%"),
            )
            _ = self._bind_mir_var(instruction.dest, field)
            self._mark_unsigned(field, mir_var_type(instruction.dest))
            return True
        if isinstance(instruction, MirBuildStrValueInstr):
            self._emit_caught_message_value(instruction)
            return True
        if isinstance(instruction, MirEndCatchInstr):
            self._emit_end_catch()
            return True
        if isinstance(instruction, MirReportUnraisableInstr):
            self._emit_report_unraisable(instruction)
            return True
        return False

    def _emit_caught_message_value(
        self: EHCodegenHost, instruction: MirBuildStrValueInstr
    ) -> None:
        pointer = self._lookup_mir_var(instruction.ptr)
        i8_pointer_type = self._ptr_to(self._int8)
        if ir_value_type(pointer) != i8_pointer_type:
            pointer = self._coerce_value_to_type(pointer, i8_pointer_type)
        length = self._lookup_mir_var(instruction.length)
        if ir_value_type(length) != self._int64:
            length = self._coerce_value_to_type(length, self._int64)
        value = self._null(self._str_type)
        value = self._insert_value(
            value,
            pointer,
            0,
            name=f"{instruction.dest.name.strip('%')}_ptr",
        )
        value = self._insert_value(
            value,
            length,
            1,
            name=instruction.dest.name.strip("%"),
        )
        _ = self._bind_mir_var(instruction.dest, value)

    def _emit_begin_catch(
        self: EHCodegenHost,
        landing_pad_value: EHIRValueLike,
        name: str = "caught_exception",
    ) -> EHIRValueLike:
        exception_pointer = self._extract_value(
            landing_pad_value,
            0,
            name=f"{name}_ptr",
        )
        begin_catch = self._get_global(EH_BEGIN_CATCH_SYMBOL)
        return self._call(begin_catch, [exception_pointer], name=name)

    def _emit_end_catch(self: EHCodegenHost) -> None:
        end_catch = self._get_global(EH_END_CATCH_SYMBOL)
        _ = self._call(end_catch, [])

    def _declare_posix_write(self: EHCodegenHost) -> EHIRValueLike:
        """Lazily declare the standard POSIX libc ``write(2, ...)`` symbol."""

        existing = self._find_global("write")
        if self._is_function_value(existing):
            return existing
        return self._create_function(
            "write",
            self._int64,
            [self._int32, self._ptr_to(self._int8), self._int64],
        )

    def _unraisable_const_string(
        self: EHCodegenHost, text: str
    ) -> tuple[EHIRValueLike, int]:
        """Create or reuse an ``i8*`` pointer and length for a static UTF-8 byte string."""

        data = text.encode("utf-8")
        i8_ptr = self._ptr_to(self._int8)
        if not data:
            return self._null(i8_ptr), 0
        digest = hashlib.sha256(data).hexdigest()[:16]
        symbol = f"__cy_unraisable_str_{digest}"
        existing = self._find_global(symbol)
        if existing is None:
            arr_type = self._array_type(self._int8, len(data))
            global_str = self._global_variable(symbol, arr_type)
            self._set_initializer(global_str, self._const(arr_type, bytearray(data)))
            self._set_global_constant(global_str, True)
            self._set_linkage(global_str, "internal")
        else:
            global_str = cast(EHIRValueLike, existing)
        zero = self._const_i32(0)
        ptr = self._gep(global_str, [zero, zero], name="unraisable_str_ptr")
        if ir_value_type(ptr) != i8_ptr:
            ptr = self._coerce_value_to_type(ptr, i8_ptr)
        return ptr, len(data)

    def _unraisable_report_helper(
        self: EHCodegenHost,
        exception_type_names: tuple[tuple[int, str], ...],
    ) -> EHIRValueLike:
        """Lazily emit a module-level internal helper to report destructor exceptions to stderr in CPython style."""

        existing = self._func_cache.get(_UNRAISABLE_REPORT_HELPER_SYMBOL)
        if existing is not None:
            return cast(EHIRValueLike, existing)
        i8_ptr = self._ptr_to(self._int8)
        helper = self._create_function(
            _UNRAISABLE_REPORT_HELPER_SYMBOL,
            self._void,
            [i8_ptr, self._int64, self._int64, i8_ptr, self._int64],
        )
        self._set_linkage(helper, "internal")
        self._func_cache[_UNRAISABLE_REPORT_HELPER_SYMBOL] = helper

        saved_builder = self._builder
        try:
            entry = self._append_basic_block(helper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            ctx_ptr, ctx_len, type_id, msg_ptr, msg_len = self._function_args(helper)
            write_fn = self._declare_posix_write()
            stderr_fd = self._const_i32(2)

            prefix_ptr, prefix_len = self._unraisable_const_string(
                "Exception ignored in: "
            )
            newline_ptr, newline_len = self._unraisable_const_string("\n")
            sep_ptr, sep_len = self._unraisable_const_string(": ")
            default_name_ptr, default_name_len = self._unraisable_const_string(
                "Exception"
            )

            _ = self._call(
                write_fn,
                [stderr_fd, prefix_ptr, self._const_i64(prefix_len)],
            )
            _ = self._call(write_fn, [stderr_fd, ctx_ptr, ctx_len])
            _ = self._call(
                write_fn,
                [stderr_fd, newline_ptr, self._const_i64(newline_len)],
            )

            name_ptr_slot = self._alloca(i8_ptr, name="unraisable_name_ptr_slot")
            name_len_slot = self._alloca(self._int64, name="unraisable_name_len_slot")

            default_block = self._append_basic_block(helper, "default_exc_name")
            emit_exc_block = self._append_basic_block(helper, "emit_exc")
            check_ptr_block = self._append_basic_block(helper, "check_msg_ptr")
            emit_msg_block = self._append_basic_block(helper, "emit_msg")
            emit_nl_block = self._append_basic_block(helper, "emit_nl")

            switch = self._switch(type_id, default_block)
            seen_ids: set[int] = set()
            for index, (exc_type_id, exc_name) in enumerate(exception_type_names):
                if exc_type_id in seen_ids:
                    continue
                seen_ids.add(exc_type_id)
                case_block = self._append_basic_block(helper, f"exc_name_{index}")
                switch.add_case(self._const_i64(exc_type_id), case_block)
                self._position_at_end(case_block)
                case_ptr, case_len = self._unraisable_const_string(exc_name)
                _ = self._store(case_ptr, name_ptr_slot)
                _ = self._store(self._const_i64(case_len), name_len_slot)
                _ = self._branch(emit_exc_block)

            self._position_at_end(default_block)
            _ = self._store(default_name_ptr, name_ptr_slot)
            _ = self._store(self._const_i64(default_name_len), name_len_slot)
            _ = self._branch(emit_exc_block)

            self._position_at_end(emit_exc_block)
            exc_name_ptr = self._load(name_ptr_slot, name="unraisable_name_ptr")
            exc_name_len = self._load(name_len_slot, name="unraisable_name_len")
            _ = self._call(write_fn, [stderr_fd, exc_name_ptr, exc_name_len])
            has_len = self._icmp_signed(
                ">",
                msg_len,
                self._const_i64(0),
                name="unraisable_has_msg_len",
            )
            _ = self._cbranch(has_len, check_ptr_block, emit_nl_block)

            self._position_at_end(check_ptr_block)
            has_ptr = self._icmp_unsigned(
                "!=",
                msg_ptr,
                self._null(i8_ptr),
                name="unraisable_has_msg_ptr",
            )
            _ = self._cbranch(has_ptr, emit_msg_block, emit_nl_block)

            self._position_at_end(emit_msg_block)
            _ = self._call(
                write_fn,
                [stderr_fd, sep_ptr, self._const_i64(sep_len)],
            )
            _ = self._call(write_fn, [stderr_fd, msg_ptr, msg_len])
            _ = self._branch(emit_nl_block)

            self._position_at_end(emit_nl_block)
            _ = self._call(
                write_fn,
                [stderr_fd, newline_ptr, self._const_i64(newline_len)],
            )
            _ = self._ret_void()
        finally:
            self._set_codegen_builder(saved_builder)
        return helper

    def _emit_report_unraisable(
        self: EHCodegenHost,
        instruction: MirReportUnraisableInstr,
    ) -> None:
        """Call the stderr non-throwing exception reporting helper at destructor catch sites."""

        helper = self._unraisable_report_helper(instruction.exception_type_names)
        ctx_ptr, ctx_len = self._unraisable_const_string(instruction.context)
        type_id = self._lookup_mir_var(instruction.type_id)
        if ir_value_type(type_id) != self._int64:
            type_id = self._coerce_value_to_type(type_id, self._int64)
        message_ptr = self._lookup_mir_var(instruction.message_ptr)
        i8_ptr = self._ptr_to(self._int8)
        if ir_value_type(message_ptr) != i8_ptr:
            message_ptr = self._coerce_value_to_type(message_ptr, i8_ptr)
        message_len = self._lookup_mir_var(instruction.message_len)
        if ir_value_type(message_len) != self._int64:
            message_len = self._coerce_value_to_type(message_len, self._int64)
        _ = self._call(
            helper,
            [ctx_ptr, self._const_i64(ctx_len), type_id, message_ptr, message_len],
        )

    def _emit_caught_exception_type_id(
        self: EHCodegenHost,
        caught_exception: EHIRValueLike,
        name: str = "caught_type_id",
    ) -> EHIRValueLike:
        reader = self._get_global(EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL)
        return self._call(reader, [caught_exception], name=name)

    def _emit_caught_exception_message_ptr(
        self: EHCodegenHost,
        caught_exception: EHIRValueLike,
        name: str = "caught_message_ptr",
    ) -> EHIRValueLike:
        reader = self._get_global(EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL)
        return self._call(reader, [caught_exception], name=name)

    def _emit_caught_exception_message_len(
        self: EHCodegenHost,
        caught_exception: EHIRValueLike,
        name: str = "caught_message_len",
    ) -> EHIRValueLike:
        reader = self._get_global(EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL)
        return self._call(reader, [caught_exception], name=name)

    def _emit_caught_exception_payload(
        self: EHCodegenHost,
        caught_exception: EHIRValueLike,
        name: str = "caught_payload",
    ) -> EHIRValueLike:
        reader = self._get_global(EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL)
        return self._call(reader, [caught_exception], name=name)

    def _emit_caught_exception_field(
        self: EHCodegenHost,
        caught_exception: EHIRValueLike,
        field: MirCaughtExceptionField,
        name: str,
    ) -> EHIRValueLike:
        if field == MirCaughtExceptionField.TYPE_ID:
            return self._emit_caught_exception_type_id(caught_exception, name)
        if field == MirCaughtExceptionField.MESSAGE_PTR:
            return self._emit_caught_exception_message_ptr(caught_exception, name)
        if field == MirCaughtExceptionField.MESSAGE_LEN:
            return self._emit_caught_exception_message_len(caught_exception, name)
        if field == MirCaughtExceptionField.PAYLOAD:
            return self._emit_caught_exception_payload(caught_exception, name)

    def _store_caught_exception_to_exception_state(
        self: EHCodegenHost,
        exception_state: EHIRValueLike,
        caught_exception: EHIRValueLike,
        *,
        name: str,
    ) -> None:
        zero = self._const_i32(0)
        flag_slot = self._gep(
            exception_state,
            [zero, self._const_i32(0)],
            name=f"{name}_flag",
        )
        object_slot = self._gep(
            exception_state,
            [zero, self._const_i32(1)],
            name=f"{name}_object",
        )
        _ = self._store(self._const_i64(1), flag_slot)

        type_id = self._emit_caught_exception_type_id(
            caught_exception,
            f"{name}_type_id",
        )
        message_pointer = self._emit_caught_exception_message_ptr(
            caught_exception,
            f"{name}_message_ptr",
        )
        message_length = self._emit_caught_exception_message_len(
            caught_exception,
            f"{name}_message_len",
        )
        payload = self._emit_caught_exception_payload(
            caught_exception,
            f"{name}_payload",
        )
        message = self._null(self._str_type)
        message = self._insert_value(
            message,
            message_pointer,
            0,
            name=f"{name}_message_ptr_value",
        )
        message = self._insert_value(
            message,
            message_length,
            1,
            name=f"{name}_message",
        )
        values: dict[str, EHIRValueLike] = {
            "type_id": type_id,
            "message": message,
            "payload": payload,
        }
        for field in EXCEPTION_OBJECT_FIELDS:
            field_slot = self._gep(
                object_slot,
                [zero, self._const_i32(field.index)],
                name=f"{name}_object_{field.name}",
            )
            value = values[field.name]
            field_type = ir_pointer_pointee(ir_value_type(field_slot))
            if ir_value_type(value) != field_type:
                value = self._coerce_value_to_type(value, field_type)
            _ = self._store(value, field_slot)
