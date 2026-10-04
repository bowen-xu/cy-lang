"""生成 catch enter/exit、payload 字段读取与 exception-state 写入。"""

from __future__ import annotations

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
)
from cyc.mir.exception_abi import EXCEPTION_OBJECT_FIELDS

__all__: list[str] = ["EHCatchFieldAccessMixin"]


class EHCatchFieldAccessMixin:
    """处理 caught exception 生命周期、字段读取与兼容状态映射。"""

    def _translate_eh_instr(self: EHCodegenHost, instruction: object) -> bool:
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
