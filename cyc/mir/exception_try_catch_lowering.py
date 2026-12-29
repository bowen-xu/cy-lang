"""Zero-cost lowering responsibility slice 3 for exception lowering."""

from __future__ import annotations

from cyc.mir.exception_lowering_host import ExceptionLoweringHost

__all__: list[str] = ["ExceptionTryCatchLoweringMixin"]

from cyc.features.exceptions.contract import (
    exception_object_value_type,
    exception_record_value_type,
)
from cyc.hir.nodes import (
    HirNameRef,
    HirRaise,
    HirRefType,
    HirTry,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.eh import (
    MirBuildStrValueInstr,
    MirCatchLandingSequence,
    MirRethrowTerminator,
    MirTryCatchLayout,
    build_try_catch_layout,
)
from cyc.mir.exception_abi import exception_object_slots
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)


def _block_is_open(block: MirBasicBlock) -> bool:
    """Return whether a terminator can still be appended to the basic block."""

    return block.terminator is None


def _merge_user_cleanup_entries(
    base: list[CleanupEntry],
    additions: list[CleanupEntry],
) -> list[CleanupEntry]:
    """Preserve existing outer cleanup entries, merge newly added function-scoped user variable cleanup registrations, and deduplicate them."""

    merged = list(base)
    seen = {(entry.kind, entry.variable_name) for entry in merged}
    for entry in additions:
        if entry.variable_name.startswith("%"):
            continue
        key = (entry.kind, entry.variable_name)
        if key not in seen:
            seen.add(key)
            merged.append(entry)
    return merged


class ExceptionTryCatchLoweringMixin:
    """Encapsulate zero-cost EH behavior for zero_cost_lowering."""

    def _lower_zero_cost_try(self: ExceptionLoweringHost, stmt: HirTry) -> None:
        mf = self._current_func
        catch_names = tuple(
            f"{index}_{caught_name or 'all'}"
            for index, (caught_name, _, _) in enumerate(stmt.except_clauses)
        )
        name_prefix = self._zero_cost_try_layout_name_prefix(mf, catch_names)
        catch_labels = tuple(f"{name_prefix}_catch_{name}" for name in catch_names)
        catches = self._zero_cost_catch_clauses(stmt.except_clauses, list(catch_labels))
        body_effect = self._zero_cost_try_body_effect_summary(
            stmt,
            self._current_hir_func,
            **self._clean_callable_context_from_var_map(),
        )
        thrown_names = self._legacy_thrown_names_from_summary(body_effect)
        layout = build_try_catch_layout(
            mf,
            name_prefix=name_prefix,
            catch_names=catch_names,
            catches=catches,
        )
        outer_cleanup_vars = list(self._cleanup_vars)
        transferred_cleanup_names: set[str] = set()

        def lower_try_body() -> None:
            self._enter_scope()
            try:
                for s in stmt.body:
                    if self._current_block.terminator is not None:
                        break
                    self._lower_stmt(s)
            finally:
                self._leave_scope()

        self._zero_cost_try_transferred_class_cleanup_stack.append(
            transferred_cleanup_names
        )
        try:
            with self._zero_cost_eh_region(layout.region):
                if self._zero_cost_catch_cleanup_stack:
                    with self._without_zero_cost_catch_body_consumption():
                        lower_try_body()
                else:
                    lower_try_body()
        finally:
            _ = self._zero_cost_try_transferred_class_cleanup_stack.pop()

        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=layout.after_block.label),
            )
        try_cleanup_vars = _merge_user_cleanup_entries(
            outer_cleanup_vars, list(self._cleanup_vars)
        )
        self.replace_cleanup_entries(list(try_cleanup_vars))

        catch_cleanup_label = self._active_zero_cost_catch_cleanup_label()
        outer_unwind_label = (
            catch_cleanup_label
            if catch_cleanup_label is not None
            else self._active_zero_cost_unwind_label()
        )
        if (
            self._is_function_exit_unwind_label(outer_unwind_label)
            and self._zero_cost_function_needs_cleanup()
        ):
            saved_block = self._current_block
            self.activate_mir_block(layout.unmatched_block)
            previous_cleanup_landing = self.set_zero_cost_cleanup_landing(True)
            try:
                if self._dynamic_cleanup_stack is not None:
                    self._emit_dynamic_cleanup_drain(mark=None, active_unwind=False)
                else:
                    self._emit_cleanup_range(0, len(try_cleanup_vars))
                self._emit_constructor_initialized_fields_cleanup()
            finally:
                _ = self.set_zero_cost_cleanup_landing(previous_cleanup_landing)
            self._current_block.terminator = MirRethrowTerminator(
                caught_exception=layout.landing_sequence.caught_exception,
                unwind_label=outer_unwind_label,
            )
            self.activate_mir_block(saved_block)
        elif outer_unwind_label is not None:
            layout.unmatched_block.terminator = MirRethrowTerminator(
                caught_exception=layout.landing_sequence.caught_exception,
                unwind_label=outer_unwind_label,
            )

        merged_cleanup_vars = self._lower_zero_cost_catch_bodies(
            stmt,
            layout,
            try_cleanup_vars,
            transferred_cleanup_names,
            thrown_names,
        )

        self.activate_mir_block(layout.after_block)
        self.replace_cleanup_entries(merged_cleanup_vars)

    def _lower_zero_cost_catch_bodies(
        self: ExceptionLoweringHost,
        stmt: HirTry,
        layout: MirTryCatchLayout,
        outer_cleanup_vars: list[CleanupEntry],
        transferred_cleanup_names: set[str],
        thrown_names: set[str] | None,
    ) -> list[CleanupEntry]:
        """Install bindings, lower the body, and consume cleanup per catch clause."""

        except_decls = stmt.except_decls
        merged_cleanup_vars = list(outer_cleanup_vars)
        for index, (catch_block, (caught_name, as_name, body)) in enumerate(
            zip(layout.catch_blocks, stmt.except_clauses)
        ):
            self.activate_mir_block(catch_block)
            self.replace_cleanup_entries(
                [
                    entry
                    for entry in outer_cleanup_vars
                    if not (
                        entry[0] == "class" and entry[1] in transferred_cleanup_names
                    )
                ]
            )
            except_decl = except_decls[index] if index < len(except_decls) else None
            cleanup_class_name = self._zero_cost_catch_cleanup_class_name(
                caught_name, thrown_names
            )
            catch_cleanup = self._build_zero_cost_catch_cleanup_layout(
                cleanup_class_name,
                layout.landing_sequence,
                name_prefix=f"zero_try_{index}",
            )
            old_binding = self._var_map.get(as_name) if as_name else None
            if as_name:
                self._bind_zero_cost_exception_record_as_name(
                    as_name,
                    except_decl,
                    layout.landing_sequence,
                )
            self._except_exception_type_stack.append(layout.landing_sequence)
            self._except_exception_payload_class_stack.append(cleanup_class_name)
            self._except_exception_decl_stack.append(except_decl if as_name else None)
            self._except_record_view_alias_stack.append(
                self._except_binding_record_view_alias_info(
                    as_name,
                    body,
                    payload_field_allowed=self._zero_cost_payload_field_allowed_for_catch_binding(
                        caught_name,
                        as_name,
                        body,
                        thrown_names,
                    ),
                    direct_alias_payload_field_allowed=True,
                )[0]
                if as_name
                else set()
            )
            self._zero_cost_catch_sequence_stack.append(layout.landing_sequence)
            self._zero_cost_catch_loop_counts.append(len(self._loop_stack))
            catch_cleanup.region.cleanup_start = len(self._cleanup_vars)
            self._zero_cost_catch_cleanup_stack.append(catch_cleanup)
            # A handler consumes its own catch first. The try may be in the block of another
            # try that is lowered with the consumption of the catch body switched off (a try
            # with a finally inside a handler); what the handler raises must still end the
            # exception the handler caught, so the switch is not carried into its body.
            consumption_suppressed = self._suppress_zero_cost_catch_body_consumption
            self.set_catch_body_consumption_suppressed(False)
            try:
                with self._zero_cost_eh_region(catch_cleanup.region):
                    self._enter_scope()
                    try:
                        for body_stmt in body:
                            if not _block_is_open(self._current_block):
                                break
                            self._lower_stmt(body_stmt)
                    finally:
                        self._leave_scope()
            finally:
                self.set_catch_body_consumption_suppressed(consumption_suppressed)
                _ = self._except_exception_type_stack.pop()
                _ = self._except_exception_payload_class_stack.pop()
                _ = self._except_exception_decl_stack.pop()
                _ = self._except_record_view_alias_stack.pop()
                _ = self._zero_cost_catch_sequence_stack.pop()
                _ = self._zero_cost_catch_cleanup_stack.pop()
                _ = self._zero_cost_catch_loop_counts.pop()
            if _block_is_open(self._current_block):
                self._emit_zero_cost_catch_consumed_cleanup(
                    cleanup_class_name,
                    layout.landing_sequence,
                )
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=layout.after_block.label),
                )
            if as_name:
                if old_binding is None:
                    _ = self._var_map.pop(as_name, None)
                else:
                    self._var_map[as_name] = old_binding
            merged_cleanup_vars = _merge_user_cleanup_entries(
                merged_cleanup_vars, list(self._cleanup_vars)
            )
            self.replace_cleanup_entries(list(outer_cleanup_vars))
        return merged_cleanup_vars

    def _zero_cost_try_layout_name_prefix(
        self: ExceptionLoweringHost, mf: MirFunction, catch_names: tuple[str, ...]
    ) -> str:
        base = "zero_try"
        if not any(f"{base}_catch_{name}" in mf.blocks for name in catch_names):
            return base
        candidate = base
        index = 1
        while any(f"{candidate}_catch_{name}" in mf.blocks for name in catch_names):
            candidate = f"{base}_{index}"
            index += 1
        return candidate

    def _bind_zero_cost_exception_record_as_name(
        self: ExceptionLoweringHost,
        as_name: str,
        except_decl: HirVarDecl | None,
        landing_sequence: MirCatchLandingSequence,
    ) -> None:
        caught_name = (
            except_decl.exception_type_name
            if isinstance(except_decl, HirVarDecl)
            else None
        )
        if caught_name in self._class_fields:
            self._bind_zero_cost_user_exception_as_name(
                as_name,
                except_decl,
                caught_name,
                landing_sequence,
            )
            return
        record_type = exception_record_value_type()
        alloc = MirVar(name=f"%{as_name}_addr", type=record_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc)
        )

        message_value = self._current_func.new_var(f"{as_name}_message")
        message_value.type = HirUnresolvedType(name="str")
        self._current_block.instructions.append(
            MirBuildStrValueInstr(
                ptr=landing_sequence.message_ptr,
                length=landing_sequence.message_len,
                dest=message_value,
            )
        )
        message_slot = self._exception_record_field_slot(
            alloc, "message", f"{as_name}_record_message_slot"
        )
        self._store_var(message_slot, message_value)

        type_slot = self._exception_record_field_slot(
            alloc, "type_id", f"{as_name}_record_type_slot"
        )
        self._store_var_int64(type_slot, landing_sequence.type_id)

        payload_slot = self._exception_record_field_slot(
            alloc, "payload", f"{as_name}_record_payload_slot"
        )
        self._store_var(payload_slot, landing_sequence.payload)

        self._var_map[as_name] = alloc
        if except_decl is not None:
            self._except_binding_resolved_types[id(except_decl)] = record_type
            state_object = MirVar(
                name=f"%{as_name}_exc_obj", type=exception_object_value_type()
            )
            self._current_func.locals.append(state_object)
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=state_object)
            )
            state_slots = exception_object_slots(state_object)
            self._bind_exception_object_field_slots(state_object, state_slots)
            self._store_var_int64(state_slots.type_id, landing_sequence.type_id)
            self._store_var(state_slots.message, message_value)
            self._store_var(state_slots.payload, landing_sequence.payload)
            self._bind_exception_slots(
                except_decl,
                state_slots,
                payload_class_name=None,
            )

    def _bind_zero_cost_user_exception_as_name(
        self: ExceptionLoweringHost,
        as_name: str,
        except_decl: HirVarDecl | None,
        caught_name: str,
        landing_sequence: MirCatchLandingSequence,
    ) -> None:
        ref_type = HirRefType(inner=HirUnresolvedType(name=caught_name))
        alloc = MirVar(name=f"%{as_name}_addr", type=ref_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc)
        )
        payload = self._current_func.new_var(f"{as_name}_payload_ref")
        payload.type = ref_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.BITCAST,
                dest=payload,
                lhs=MirOperand(kind="var", value=landing_sequence.payload),
                rhs=MirOperand(kind="type", value=ref_type),
            )
        )
        self._store_var(alloc, payload)
        self._var_map[as_name] = alloc
        if except_decl is not None:
            self._except_binding_resolved_types[id(except_decl)] = ref_type
            state_object = MirVar(
                name=f"%{as_name}_exc_obj", type=exception_object_value_type()
            )
            self._current_func.locals.append(state_object)
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=state_object)
            )
            state_slots = exception_object_slots(state_object)
            self._bind_exception_object_field_slots(state_object, state_slots)
            self._store_var_int64(state_slots.type_id, landing_sequence.type_id)
            message_value = self._current_func.new_var(f"{as_name}_message")
            message_value.type = HirUnresolvedType(name="str")
            self._current_block.instructions.append(
                MirBuildStrValueInstr(
                    ptr=landing_sequence.message_ptr,
                    length=landing_sequence.message_len,
                    dest=message_value,
                )
            )
            self._store_var(state_slots.message, message_value)
            self._store_var(state_slots.payload, landing_sequence.payload)
            self._bind_exception_slots(
                except_decl,
                state_slots,
                payload_class_name=caught_name,
            )

    def _lower_bare_raise(self: ExceptionLoweringHost) -> None:
        if not self._except_exception_type_stack:
            raise TypeError("bare raise is only valid inside except")
        if self._uses_zero_cost_exceptions() and self._zero_cost_catch_sequence_stack:
            self._emit_zero_cost_current_exception_rethrow()
            return
        caught_state = self._except_exception_type_stack[-1]
        if self._exc_state is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            return

        self._copy_exception_state(
            caught_state, self._exc_state, "bare_raise_exc", flag_name="exc_on"
        )
        self._emit_exception_transfer(self._exc_state, emit_pending_destructors=True)

    def _is_except_binding_reraise(self: ExceptionLoweringHost, stmt: HirRaise) -> bool:
        expr = stmt.expr
        return (
            isinstance(expr, HirNameRef)
            and isinstance(expr.resolved_def, HirVarDecl)
            and expr.resolved_def.is_exception_binding
        )

    def _is_current_except_record_view_alias_reraise(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> bool:
        if (
            not self._uses_zero_cost_exceptions()
            or not self._zero_cost_catch_sequence_stack
            or self._suppress_zero_cost_catch_body_consumption
        ):
            return False
        if not self._except_record_view_alias_stack:
            return False
        expr = stmt.expr
        return (
            isinstance(expr, HirNameRef)
            and expr.name in self._except_record_view_alias_stack[-1]
        )
