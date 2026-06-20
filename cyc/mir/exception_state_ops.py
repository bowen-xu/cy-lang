"""MIR helpers for reading and writing migration-period exception state."""

from __future__ import annotations

from cyc.hir.nodes import HirUnresolvedType, HirUrefType
from cyc.mir.exception_abi import (
    EXCEPTION_OBJECT_FIELDS,
    EXCEPTION_STATE_FIELDS,
    ExceptionObjectSlots,
    ExceptionObjectValues,
    exception_object_value_field,
    exception_object_values,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class ExplicitExceptionOpsMixin:
    """Shared load/store operations for explicit exception state slots."""

    def _bind_exception_state_param_slots(self, hidden) -> None:
        self._bind_exception_state_field_slots(hidden.param, hidden.slots)
        self._exc_state = hidden.slots

    def _bind_exception_state_field_slots(self, state_addr: MirVar, slots) -> None:
        slot_by_name = slots.as_meta()
        for field in EXCEPTION_STATE_FIELDS:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP,
                dest=slot_by_name[field.name],
                lhs=MirOperand(kind="var", value=state_addr),
                rhs=MirOperand(kind="const", value=field.index),
            ))
        self._bind_exception_object_field_slots(slots.object, slots)

    def _bind_exception_object_field_slots(self, object_addr: MirVar, slots) -> None:
        slot_by_name = slots.as_meta()
        for field in EXCEPTION_OBJECT_FIELDS:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP,
                dest=slot_by_name[field.name],
                lhs=MirOperand(kind="var", value=object_addr),
                rhs=MirOperand(kind="const", value=field.index),
            ))

    def _clear_exception_state(self, exc_state) -> None:
        self._store_inactive_exception_state(exc_state)

    def _copy_exception_state(
        self,
        source,
        target,
        name: str,
        *,
        flag_name: str = "exc_on",
    ) -> None:
        self._store_exception_values(
            target,
            self._load_exception_values_from_state(source, name),
            flag_name=flag_name,
        )

    def _copy_exception_object_slots_to_state(
        self,
        source: ExceptionObjectSlots,
        target,
        name: str,
        *,
        flag_name: str = "exc_on",
    ) -> None:
        self._store_exception_values(
            target,
            self._load_exception_values_from_slots(
                source.type_id,
                source.message,
                source.payload,
                name,
                payload_class_name=source.payload_class_name,
            ),
            flag_name=flag_name,
        )

    def _load_exception_values_from_state(
        self,
        source,
        name: str,
    ) -> ExceptionObjectValues:
        return self._load_exception_object_values(self._exception_state_object_slots(source), name)

    def _load_exception_state_flag(self, source, name: str) -> MirVar:
        return self._load_int64(source.flag, name)

    def _load_exception_state_type_id(self, source, name: str) -> MirVar:
        return self._load_int64(self._exception_state_value_slot(source, "type_id"), name)

    def _load_exception_state_message(self, source, name: str) -> MirVar:
        return self._load_str(self._exception_state_value_slot(source, "message"), name)

    def _load_exception_state_payload(self, source, name: str) -> MirVar:
        return self._load_payload(self._exception_state_value_slot(source, "payload"), name)

    def _exception_state_payload_class_name(self, source) -> str | None:
        return getattr(source, "payload_class_name", None)

    def _exception_state_object_slots(self, source) -> ExceptionObjectSlots:
        return ExceptionObjectSlots(
            object=source.object,
            type_id=source.type_id,
            message=source.message,
            payload=source.payload,
            payload_class_name=source.payload_class_name,
        )

    def _exception_state_value_slot(self, source, field_name: str) -> MirVar:
        if field_name == "type_id":
            return source.type_id
        if field_name == "message":
            return source.message
        if field_name == "payload":
            return source.payload
        raise KeyError(f"Unknown exception state value field {field_name}")

    def _exception_state_propagates_to_caller(self, source) -> bool:
        return bool(getattr(source, "propagates_to_caller", False))

    def _load_exception_object_values(
        self,
        source: ExceptionObjectSlots,
        name: str,
    ) -> ExceptionObjectValues:
        return self._load_exception_values_from_slots(
            source.type_id,
            source.message,
            source.payload,
            name,
            payload_class_name=source.payload_class_name,
        )

    def _load_exception_values_from_slots(
        self,
        type_slot: MirVar,
        message_slot: MirVar,
        payload_slot: MirVar,
        name: str,
        *,
        payload_class_name: str | None,
    ) -> ExceptionObjectValues:
        return exception_object_values(
            type_id=self._load_int64(type_slot, f"{name}_type"),
            message=self._load_str(message_slot, f"{name}_message"),
            payload=self._load_payload(payload_slot, f"{name}_payload"),
            payload_class_name=payload_class_name,
        )

    def _store_exception_values(
        self,
        target,
        values: ExceptionObjectValues,
        *,
        flag_name: str = "exc_on",
    ) -> None:
        self._store_active_exception_state(
            target,
            values,
            flag_name=flag_name,
        )

    def _store_builtin_exception_state(
        self,
        target,
        exception_name: str,
        message_value: MirVar | None,
    ) -> None:
        self._store_active_exception_state(
            target,
            exception_object_values(
                type_id=self._exception_type_id(exception_name),
                message=message_value,
                payload=None,
                payload_class_name=None,
            ),
        )

    def _store_user_exception_object_state(
        self,
        target,
        class_name: str,
        payload_value: MirVar,
    ) -> None:
        self._store_active_exception_state(
            target,
            exception_object_values(
                type_id=self._type_id(HirUnresolvedType(name=class_name)),
                message=None,
                payload=payload_value,
                payload_class_name=class_name,
            ),
        )

    def _store_active_exception_state(
        self,
        target,
        values: ExceptionObjectValues,
        *,
        flag_name: str = "exc_on",
        type_name: str = "exc_type_value",
        message_name: str = "exc_message_empty",
    ) -> None:
        self._store_int64(target.flag, 1, flag_name)
        self._store_active_exception_object(
            self._exception_state_object_slots(target),
            values,
            type_name=type_name,
            message_name=message_name,
        )
        target.payload_class_name = exception_object_value_field(values, "payload_class_name")

    def _store_active_exception_object(
        self,
        target: ExceptionObjectSlots,
        values: ExceptionObjectValues,
        *,
        type_name: str = "exc_type_value",
        message_name: str = "exc_message_empty",
    ) -> None:
        type_id_value = exception_object_value_field(values, "type_id")
        message_value = exception_object_value_field(values, "message")
        payload_value = exception_object_value_field(values, "payload")
        if isinstance(type_id_value, MirVar):
            self._store_var_int64(target.type_id, type_id_value)
        else:
            self._store_int64(target.type_id, type_id_value, type_name)
        if message_value is None:
            self._store_empty_str(target.message, message_name)
        else:
            self._store_var(target.message, message_value)
        if payload_value is None:
            self._store_null_payload(target.payload)
        else:
            self._store_var(target.payload, payload_value)

    def _store_inactive_exception_state(
        self,
        target,
        *,
        flag_name: str = "exc_off",
        type_name: str = "exc_type_none",
        message_name: str = "exc_message_empty",
    ) -> None:
        self._store_int64(target.flag, 0, flag_name)
        self._store_inactive_exception_object(
            self._exception_state_object_slots(target),
            type_name=type_name,
            message_name=message_name,
        )
        target.payload_class_name = None

    def _store_inactive_exception_object(
        self,
        target: ExceptionObjectSlots,
        *,
        type_name: str = "exc_type_none",
        message_name: str = "exc_message_empty",
    ) -> None:
        self._store_int64(target.type_id, 0, type_name)
        self._store_empty_str(target.message, message_name)
        self._store_null_payload(target.payload)

    def _store_null_payload(self, payload_slot: MirVar) -> None:
        null_payload = self._current_func.new_var("exc_payload_null")
        null_payload.type = HirUrefType()
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ZERO, dest=null_payload))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=null_payload),
            rhs=MirOperand(kind="var", value=payload_slot),
        ))
