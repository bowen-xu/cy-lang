"""Build catch matching and clean up consumed exception payloads."""

from __future__ import annotations

from cyc.exceptions import (
    BUILTIN_EXCEPTIONS,
    exception_class_matches,
    exception_matches,
)
from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.nodes import (
    HirPrimitiveType,
    HirRaise,
    HirUnresolvedType,
    HirUrefType,
    PrimitiveKind,
)
from cyc.mir.eh import (
    MirCatchClause,
    MirCatchLandingSequence,
    MirEndCatchInstr,
)
from cyc.mir.exception_abi import ExceptionObjectSlots
from cyc.mir.exception_contract import DYNAMIC_PAYLOAD_CLEANUP_CLASS_NAME
from cyc.mir.exception_flow_contract import ExceptionClause
from cyc.mir.exception_lowering_contract import ExceptionLoweringStateSlots
from cyc.mir.exception_lowering_host import ExceptionLoweringHost
from cyc.mir.ir import (
    MirBasicBlock,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)

__all__: list[str] = ["ExceptionCatchPayloadCleanupMixin"]


def _block_is_open(block: MirBasicBlock) -> bool:
    """Return whether the basic block still allows appending a terminator."""

    return block.terminator is None


class ExceptionCatchPayloadCleanupMixin:
    """Handle catch type dispatch and payload lifetime closure."""

    def _emit_except_type_checks(
        self: ExceptionLoweringHost,
        exc_type_value: MirVar,
        except_clauses: list[ExceptionClause],
        except_blocks: list[MirBasicBlock],
        unmatched_block: MirBasicBlock,
    ) -> None:
        for index, ((caught_name, _, _), except_block) in enumerate(
            zip(except_clauses, except_blocks)
        ):
            if (
                caught_name not in BUILTIN_EXCEPTIONS
                and caught_name not in self._class_fields
            ):
                raise NotImplementedError(
                    "except currently supports built-in exceptions or class "
                    + f"exception types, got {caught_name}"
                )
            next_block = (
                self._current_func.new_block(f"except_check_{index + 1}")
                if index + 1 < len(except_blocks)
                else unmatched_block
            )
            match_var = self._except_match_var(exc_type_value, caught_name)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=match_var),
                rhs=MirOperand(
                    kind="const", value=(except_block.label, next_block.label)
                ),
            )
            if index + 1 < len(except_blocks):
                self.activate_mir_block(next_block)

    def _zero_cost_catch_clauses(
        self: ExceptionLoweringHost,
        except_clauses: list[ExceptionClause],
        catch_labels: list[str],
    ) -> tuple[MirCatchClause, ...]:
        """Expand exact EH dispatch cases in source order.

        Base-class catches expand into multiple stable type IDs; encountering
        ``BaseException`` forms a true catch-all, making subsequent source
        branches unreachable by language semantics.
        """

        catches: list[MirCatchClause] = []
        seen_type_ids: set[int] = set()
        for (caught_name, as_name, _), target_label in zip(
            except_clauses, catch_labels
        ):
            if caught_name == "BaseException":
                catches.append(
                    MirCatchClause(
                        type_name=None,
                        type_id=None,
                        target_label=target_label,
                        binding_name=as_name,
                    )
                )
                break

            expanded = self._zero_cost_exact_catch_types(caught_name)
            for type_name, type_id in expanded:
                if type_id in seen_type_ids:
                    continue
                seen_type_ids.add(type_id)
                catches.append(
                    MirCatchClause(
                        type_name=type_name,
                        type_id=type_id,
                        target_label=target_label,
                        binding_name=as_name,
                    )
                )
        return tuple(catches)

    def _zero_cost_exact_catch_types(
        self: ExceptionLoweringHost, caught_name: str
    ) -> list[tuple[str, int]]:
        if (
            caught_name not in BUILTIN_EXCEPTIONS
            and caught_name not in self._class_fields
        ):
            raise NotImplementedError(
                "except currently supports built-in exceptions or class "
                + f"exception types, got {caught_name}"
            )

        result: list[tuple[str, int]] = []
        for name in sorted(BUILTIN_EXCEPTIONS):
            if exception_matches(name, caught_name):
                result.append((name, self._exception_type_id(name)))
        for class_name in sorted(self._class_fields):
            if self._exception_class_matches(class_name, caught_name):
                result.append(
                    (class_name, self._type_id(HirUnresolvedType(name=class_name)))
                )
        return result

    def _except_match_var(
        self: ExceptionLoweringHost, exc_type_value: MirVar, caught_name: str
    ) -> MirVar:
        if caught_name == "BaseException":
            match_var = self._current_func.new_var("except_is_base")
            match_var.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CMP_NE,
                    dest=match_var,
                    lhs=MirOperand(kind="var", value=exc_type_value),
                    rhs=MirOperand(kind="const", value=0),
                )
            )
            return match_var

        # The comparisons end up in the program. The order of the set of builtin names depends
        # on the hash seed of the compiler process, so it is walked in sorted order; the
        # classes follow their declaration order.
        matching_ids = [
            self._exception_type_id(name)
            for name in sorted(BUILTIN_EXCEPTIONS)
            if exception_matches(name, caught_name)
        ]
        matching_ids.extend(
            self._type_id(HirUnresolvedType(name=class_name))
            for class_name in self._class_fields
            if self._exception_class_matches(class_name, caught_name)
        )
        if len(matching_ids) == 1:
            return self._compare_exception_type(exc_type_value, matching_ids[0])
        result = self._current_func.new_var("except_match")
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        result_slot = self._alloc_bool("except_match_addr")
        self._store_bool(result_slot, 0, "except_no")
        merge_block = self._current_func.new_block("except_match_merge")
        for index, type_id in enumerate(matching_ids):
            set_block = self._current_func.new_block(f"except_match_set_{index}")
            next_block = (
                self._current_func.new_block(f"except_match_next_{index}")
                if index + 1 < len(matching_ids)
                else merge_block
            )
            is_match = self._compare_exception_type(exc_type_value, type_id)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(set_block.label, next_block.label)),
            )
            self.activate_mir_block(set_block)
            self._store_bool(result_slot, 1, "except_yes")
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=merge_block.label),
            )
            self.activate_mir_block(next_block)
        self.activate_mir_block(merge_block)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result,
                lhs=MirOperand(kind="var", value=result_slot),
            )
        )
        return result

    def _exception_class_matches(
        self: ExceptionLoweringHost, raised_class: str, caught_name: str
    ) -> bool:
        if caught_name in self._class_fields:
            return self._is_subclass_name(raised_class, caught_name)
        if caught_name not in BUILTIN_EXCEPTIONS:
            return False
        return exception_class_matches(
            raised_class,
            caught_name,
            self._classes,
            direct_nominal_base_names,
        )

    def _store_exception_payload(
        self: ExceptionLoweringHost,
        state: ExceptionLoweringStateSlots,
        stmt: HirRaise,
    ) -> None:
        message_var = self._raise_message_value(stmt)
        self._store_builtin_exception_state(
            state, self._raise_exception_name(stmt), message_var
        )

    def _load_payload(self: ExceptionLoweringHost, slot: MirVar, name: str) -> MirVar:
        value = self._current_func.new_var(name)
        value.type = HirUrefType()
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value,
                lhs=MirOperand(kind="var", value=slot),
            )
        )
        return value

    def _emit_active_caught_exception_payload_cleanup(
        self: ExceptionLoweringHost,
    ) -> None:
        if self._uses_zero_cost_exceptions() and self._zero_cost_catch_sequence_stack:
            return
        if (
            not self._except_exception_type_stack
            or not self._except_exception_payload_class_stack
        ):
            return
        self._emit_caught_exception_payload_cleanup(
            self._except_exception_type_stack[-1],
            self._except_exception_payload_class_stack[-1],
        )

    def _emit_active_zero_cost_end_catch(self: ExceptionLoweringHost) -> None:
        if (
            not self._uses_zero_cost_exceptions()
            or not self._zero_cost_catch_sequence_stack
            or self._current_block.terminator is not None
        ):
            return
        payload_classes = self._except_exception_payload_class_stack
        sequences = self._zero_cost_catch_sequence_stack
        for index in range(len(sequences) - 1, -1, -1):
            if self._current_block.terminator is not None:
                return
            class_name = (
                payload_classes[index] if index < len(payload_classes) else None
            )
            self._emit_zero_cost_catch_consumed_cleanup(
                class_name,
                sequences[index],
            )

    def _emit_zero_cost_end_catch_left_by_a_loop_exit(
        self: ExceptionLoweringHost, loop_count: int
    ) -> None:
        """End the catches of any handlers a ``break`` or ``continue`` leaves.

        A loop exit leaves every handler whose body started inside the loop. One that leaves
        only a loop of the handler body itself leaves no handler: its exception stays
        caught until the handler goes on, and ending it here would destroy its payload a
        second time when the handler is left.

        Args:
            loop_count: Number of loops on the loop stack; the statement leaves the
                innermost.
        """

        if (
            not self._uses_zero_cost_exceptions()
            or self._current_block.terminator is not None
            or not self._zero_cost_catch_loop_counts
        ):
            return
        payload_classes = self._except_exception_payload_class_stack
        sequences = self._zero_cost_catch_sequence_stack
        loop_counts = self._zero_cost_catch_loop_counts
        for index in range(len(sequences) - 1, -1, -1):
            if self._current_block.terminator is not None:
                return
            if index >= len(loop_counts) or loop_counts[index] < loop_count:
                break
            class_name = (
                payload_classes[index] if index < len(payload_classes) else None
            )
            self._emit_zero_cost_catch_consumed_cleanup(
                class_name,
                sequences[index],
            )

    def _emit_zero_cost_catch_consumed_cleanup(
        self: ExceptionLoweringHost,
        class_name: str | None,
        landing_sequence: MirCatchLandingSequence,
    ) -> None:
        if class_name == DYNAMIC_PAYLOAD_CLEANUP_CLASS_NAME:
            self._emit_exception_payload_dynamic_value_cleanup(
                landing_sequence.payload,
                landing_sequence.type_id,
            )
        elif class_name is not None:
            self._emit_exception_payload_value_cleanup(
                landing_sequence.payload, class_name
            )
        self._current_block.instructions.append(MirEndCatchInstr())

    def _emit_zero_cost_catch_consumed_cleanup_unless_payload(
        self: ExceptionLoweringHost,
        class_name: str | None,
        landing_sequence: MirCatchLandingSequence,
        replacement_payload: MirVar,
    ) -> None:
        if class_name is None:
            self._current_block.instructions.append(MirEndCatchInstr())
            return

        same_payload = self._current_func.new_var("catch_cleanup_same_payload")
        same_payload.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=same_payload,
                lhs=MirOperand(kind="var", value=landing_sequence.payload),
                rhs=MirOperand(kind="var", value=replacement_payload),
            )
        )
        cleanup_block = self._current_func.new_block("catch_cleanup_old_payload")
        keep_block = self._current_func.new_block("catch_cleanup_keep_payload")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=same_payload),
            rhs=MirOperand(kind="const", value=(keep_block.label, cleanup_block.label)),
        )
        self.activate_mir_block(cleanup_block)
        if class_name == DYNAMIC_PAYLOAD_CLEANUP_CLASS_NAME:
            self._emit_exception_payload_dynamic_value_cleanup(
                landing_sequence.payload,
                landing_sequence.type_id,
            )
        else:
            self._emit_exception_payload_value_cleanup(
                landing_sequence.payload, class_name
            )
        if _block_is_open(self._current_block):
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=keep_block.label),
            )
        self.activate_mir_block(keep_block)
        self._current_block.instructions.append(MirEndCatchInstr())

    def _emit_active_caught_exception_payload_cleanup_unless_payload(
        self: ExceptionLoweringHost, payload_value: MirVar
    ) -> None:
        if (
            not self._except_exception_type_stack
            or not self._except_exception_payload_class_stack
        ):
            return
        caught_state = self._except_exception_type_stack[-1]
        active_payload = self._load_exception_state_payload(
            caught_state, "active_exc_payload"
        )
        same_payload = self._current_func.new_var("record_raise_same_payload")
        same_payload.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=same_payload,
                lhs=MirOperand(kind="var", value=active_payload),
                rhs=MirOperand(kind="var", value=payload_value),
            )
        )
        cleanup_block = self._current_func.new_block("record_raise_old_payload_cleanup")
        keep_block = self._current_func.new_block("record_raise_old_payload_keep")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=same_payload),
            rhs=MirOperand(kind="const", value=(keep_block.label, cleanup_block.label)),
        )
        self.activate_mir_block(cleanup_block)
        self._emit_caught_exception_payload_cleanup(
            caught_state,
            self._except_exception_payload_class_stack[-1],
        )
        if _block_is_open(self._current_block):
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=keep_block.label),
            )
        self.activate_mir_block(keep_block)

    def _emit_caught_exception_payload_cleanup(
        self: ExceptionLoweringHost,
        exc_state: ExceptionLoweringStateSlots,
        class_name: str | None = None,
    ) -> None:
        self._emit_exception_object_payload_cleanup(
            self._exception_state_object_slots(exc_state),
            class_name,
        )

    def _emit_exception_object_payload_cleanup(
        self: ExceptionLoweringHost,
        slots: ExceptionObjectSlots,
        class_name: str | None = None,
    ) -> None:
        self._emit_exception_payload_cleanup_by_slots(
            slots.payload, slots.type_id, class_name
        )

    def _emit_exception_payload_cleanup_by_slots(
        self: ExceptionLoweringHost,
        payload_slot: MirVar,
        type_slot: MirVar,
        class_name: str | None = None,
    ) -> None:
        if class_name is not None:
            self._emit_exception_payload_slot_cleanup(payload_slot, class_name)
            return
        self._emit_exception_payload_dynamic_cleanup(payload_slot, type_slot)

    def _emit_exception_payload_dynamic_cleanup(
        self: ExceptionLoweringHost, payload_slot: MirVar, type_slot: MirVar
    ) -> None:
        class_names = self._exception_payload_class_names()
        if not class_names:
            return

        exc_type_value = self._load_int64(type_slot, "payload_cleanup_type")
        payload_value = self._load_payload(payload_slot, "caught_exc_payload")
        self._emit_exception_payload_dynamic_value_cleanup(
            payload_value, exc_type_value
        )
