"""Responsibility slice 5 of raise_construction for exception lowering."""

from __future__ import annotations

from cyc.mir.exception_lowering_host import ExceptionLoweringHost

__all__: list[str] = ["ExceptionRaiseConstructorCleanupMixin"]

from cyc.hir.nodes import (
    HirPrimitiveType,
    HirUnresolvedType,
    HirUrefType,
    PrimitiveKind,
)
from cyc.mir.constructor_cleanup_state import ConstructorCleanupContext
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirBeginCatchInstr,
    MirBuildStrValueInstr,
    MirCatchClause,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirEndCatchInstr,
    MirLandingPad,
    MirResumeTerminator,
    MirRethrowTerminator,
    MirThrowTerminator,
)
from cyc.mir.exception_abi import exception_object_values
from cyc.mir.ir import (
    MirBasicBlock,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)


class ExceptionRaiseConstructorCleanupMixin:
    """Encapsulate zero-cost EH behavior related to raise_construction."""

    def _build_zero_cost_payload_ctor_cleanup_landing(
        self: ExceptionLoweringHost,
        obj_ref: MirVar,
        class_name: str,
        initialized_fields: list[str] | None = None,
    ) -> MirBasicBlock:
        if initialized_fields is None:
            initialized_fields = []
        original_unwind_label = self._active_zero_cost_unwind_label()
        cleanup_block = self._current_func.new_block("payload_ctor_cleanup_landing")
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[]
            if original_unwind_label is None
            else [
                MirCatchClause(
                    type_name=None, type_id=None, target_label=cleanup_block.label
                )
            ],
        )
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        previous_block = self._current_block
        self.activate_mir_block(cleanup_block)
        if original_unwind_label is None:
            self._emit_payload_ctor_fields_cleanup(
                obj_ref, class_name, initialized_fields
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.RAW_DEALLOC,
                    lhs=MirOperand(kind="var", value=obj_ref),
                )
            )
            self._current_block.terminator = MirResumeTerminator(
                landing_pad=landing_pad.result
            )
            self.activate_mir_block(previous_block)
            return cleanup_block

        caught_exception = MirVar(
            name=f"%{cleanup_block.label}_exception", type=HirUrefType()
        )
        type_id = MirVar(
            name=f"%{cleanup_block.label}_type",
            type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        message_ptr = MirVar(
            name=f"%{cleanup_block.label}_message_ptr", type=HirUrefType()
        )
        message_len = MirVar(
            name=f"%{cleanup_block.label}_message_len",
            type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        payload = MirVar(name=f"%{cleanup_block.label}_payload", type=HirUrefType())
        self._current_func.locals.extend(
            [caught_exception, type_id, message_ptr, message_len, payload]
        )
        cleanup_block.instructions.extend(
            [
                MirBeginCatchInstr(
                    landing_pad=landing_pad.result, dest=caught_exception
                ),
                MirCaughtExceptionFieldInstr(
                    caught_exception=caught_exception,
                    field=MirCaughtExceptionField.TYPE_ID,
                    dest=type_id,
                ),
                MirCaughtExceptionFieldInstr(
                    caught_exception=caught_exception,
                    field=MirCaughtExceptionField.MESSAGE_PTR,
                    dest=message_ptr,
                ),
                MirCaughtExceptionFieldInstr(
                    caught_exception=caught_exception,
                    field=MirCaughtExceptionField.MESSAGE_LEN,
                    dest=message_len,
                ),
                MirCaughtExceptionFieldInstr(
                    caught_exception=caught_exception,
                    field=MirCaughtExceptionField.PAYLOAD,
                    dest=payload,
                ),
            ]
        )
        self._emit_payload_ctor_fields_cleanup(
            obj_ref, class_name, initialized_fields
        )
        # Field destruction may split basic blocks; append subsequent instructions to the current active block.
        active_block = self._current_block
        active_block.instructions.append(
            MirInstr(
                opcode=Opcode.RAW_DEALLOC,
                lhs=MirOperand(kind="var", value=obj_ref),
            )
        )
        message = self._current_func.new_var(f"{cleanup_block.label}_message")
        message.type = HirUnresolvedType(name="str")
        active_block.instructions.append(
            MirBuildStrValueInstr(
                ptr=message_ptr,
                length=message_len,
                dest=message,
            )
        )
        thrown_object = self._build_zero_cost_exception_object_from_values(
            exception_object_values(
                type_id=type_id,
                message=message,
                payload=payload,
                payload_class_name=None,
            ),
            f"{cleanup_block.label}_rethrow",
        )
        self._current_block.instructions.append(MirEndCatchInstr())
        self._current_block.terminator = MirThrowTerminator(
            exception_object=thrown_object.object,
            unwind_label=original_unwind_label,
        )
        self.activate_mir_block(previous_block)
        return cleanup_block

    def _emit_payload_ctor_fields_cleanup(
        self: ExceptionLoweringHost,
        obj_ref: MirVar,
        class_name: str,
        initialized_fields: list[str],
    ) -> None:
        """Clean up initialized fields in active-exception mode on a construction-failure landing."""

        previous = self.set_zero_cost_cleanup_landing(True)
        try:
            self._emit_class_fields_cleanup_for_addr(
                obj_ref, class_name, initialized_fields
            )
        finally:
            _ = self.set_zero_cost_cleanup_landing(previous)

    def _zero_cost_class_fields_unwind_label(
        self: ExceptionLoweringHost,
        address: MirVar,
        class_name: str,
        fields: list[str] | None,
        parent_unwind_label: str | None,
        *,
        field_flags_alloc: MirVar | None = None,
    ) -> str:
        """Clean up remaining initialized fields of the object in reverse order before exception propagation."""

        cleanup_block = self._current_func.new_block("class_fields_cleanup_landing")
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[]
            if parent_unwind_label is None
            else [
                MirCatchClause(
                    type_name=None, type_id=None, target_label=cleanup_block.label
                )
            ],
        )
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        saved_block = self._current_block
        self.activate_mir_block(cleanup_block)
        caught_exception = None
        if parent_unwind_label is not None:
            caught_exception = self._current_func.new_var(
                f"{cleanup_block.label}_exception"
            )
            caught_exception.type = HirUrefType()
            cleanup_block.instructions.append(
                MirBeginCatchInstr(
                    landing_pad=landing_pad.result, dest=caught_exception
                )
            )
        previous = self.set_zero_cost_cleanup_landing(True)
        try:
            self._emit_class_fields_cleanup_for_addr(
                address, class_name, fields, field_flags_alloc=field_flags_alloc
            )
        finally:
            _ = self.set_zero_cost_cleanup_landing(previous)
        if caught_exception is None:
            self._current_block.terminator = MirResumeTerminator(
                landing_pad=landing_pad.result
            )
        else:
            self._current_block.terminator = MirRethrowTerminator(
                caught_exception=caught_exception, unwind_label=parent_unwind_label
            )
        self.activate_mir_block(saved_block)
        return cleanup_block.label

    def _emit_class_fields_cleanup_for_addr(
        self: ExceptionLoweringHost,
        obj_ref: MirVar,
        class_name: str,
        initialized_fields: list[str] | None = None,
        *,
        field_flags_alloc: MirVar | None = None,
    ) -> None:
        cls = self._classes.get(class_name)
        field_types = cls.field_types if cls is not None else {}
        field_indexes = self._class_fields.get(class_name, {})
        field_names = list(field_indexes)
        if initialized_fields is not None:
            initialized = set(initialized_fields)
            field_names = [
                field_name for field_name in field_names if field_name in initialized
            ]
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        for index in range(len(field_names) - 1, -1, -1):
            field_name = field_names[index]
            field_type = field_types.get(field_name)
            if field_type is None:
                continue
            has_effect = self._type_cleanup_has_effect(field_type, set())
            if field_flags_alloc is not None and not has_effect:
                continue
            next_field_block = None
            if field_flags_alloc is not None:
                flag_ptr = self._current_func.new_var(f"{field_name}_flag_ptr")
                flag_ptr.type = bool_type
                was_init = self._current_func.new_var(f"{field_name}_was_init")
                was_init.type = bool_type
                self._current_block.instructions.extend(
                    (
                        MirInstr(
                            opcode=Opcode.GEP,
                            dest=flag_ptr,
                            lhs=MirOperand(kind="var", value=field_flags_alloc),
                            rhs=MirOperand(kind="const", value=field_indexes[field_name]),
                        ),
                        MirInstr(
                            opcode=Opcode.LOAD,
                            dest=was_init,
                            lhs=MirOperand(kind="var", value=flag_ptr),
                        ),
                    )
                )
                destroy_field_block = self._current_func.new_block(
                    f"{field_name}_guarded_destroy"
                )
                next_field_block = self._current_func.new_block(
                    f"{field_name}_guarded_next"
                )
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR_COND,
                    lhs=MirOperand(kind="var", value=was_init),
                    rhs=MirOperand(
                        kind="const",
                        value=(destroy_field_block.label, next_field_block.label),
                    ),
                )
                self.activate_mir_block(destroy_field_block)
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="const", value=False, type=bool_type),
                        rhs=MirOperand(kind="var", value=flag_ptr),
                    )
                )
            field_addr = self._current_func.new_var(f"{field_name}_cleanup_addr")
            field_addr.type = field_type
            field_addr.type_hint = self._class_name_from_type(field_type)
            self._apply_class_field_callable_storage_metadata(
                field_addr, class_name, field_name, field_type
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.GEP,
                    dest=field_addr,
                    lhs=MirOperand(kind="var", value=obj_ref),
                    rhs=MirOperand(kind="const", value=field_indexes[field_name]),
                )
            )
            previous_unwind_label = self._field_cleanup_unwind_label
            if (
                index
                and has_effect
                and any(
                    previous_type is not None
                    and self._type_cleanup_has_effect(previous_type, set())
                    for previous_type in (
                        field_types.get(name) for name in field_names[:index]
                    )
                )
                and self._uses_zero_cost_exceptions()
                and not self._emitting_zero_cost_cleanup_landing
                and not self._propagating_exception_cleanup
            ):
                parent = self._class_destructor_cleanup_range_unwind_label()
                if parent is None:
                    parent = self._active_zero_cost_call_unwind_label()
                if parent is None:
                    parent = self._zero_cost_function_cleanup_unwind_label()
                self.set_field_cleanup_unwind_label(
                    self._zero_cost_class_fields_unwind_label(
                        obj_ref,
                        class_name,
                        field_names[:index],
                        parent,
                        field_flags_alloc=field_flags_alloc,
                    )
                )
            try:
                self._emit_destructor_for_address(field_addr, field_type)
            finally:
                self.set_field_cleanup_unwind_label(previous_unwind_label)
            if next_field_block is not None:
                if self._current_block.terminator is None:
                    self._current_block.terminator = MirInstr(
                        opcode=Opcode.BR,
                        lhs=MirOperand(kind="const", value=next_field_block.label),
                    )
                self.activate_mir_block(next_field_block)

    def _constructor_cleanup_context(
        self: ExceptionLoweringHost,
    ) -> ConstructorCleanupContext | None:
        stack = self._constructor_cleanup_context_stack
        if not stack:
            return None
        return stack[-1]
