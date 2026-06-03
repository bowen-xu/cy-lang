"""MIR lowering helpers for the current built-in exception model."""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
from cyc.hir.nodes import HirCall, HirNameRef, HirPrimitiveType, HirRaise, HirTry, HirUnresolvedType, PrimitiveKind
from cyc.mir.exception_abi import ExceptionStateSlots, builtin_exception_type_id
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.scalar_slots import ScalarSlotLoweringMixin


class ExceptionLoweringMixin(ScalarSlotLoweringMixin):
    """Lower local ``try``/``catch`` with built-in exception type matching."""

    def _init_exception_lowering_state(self) -> None:
        self._exc_state: ExceptionStateSlots | None = None
        self._try_stack: list[dict] = []
        self._catch_exception_type_stack: list[MirVar] = []

    def _lower_raise(self, stmt: HirRaise):
        if stmt.expr is None:
            self._lower_bare_raise()
            return
        if not self._exc_state:
            self._raise_exception_name(stmt)
            self._emit_pending_destructors()
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            return

        self._store_exception_payload(self._exc_state, stmt)
        if self._try_stack:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=self._try_stack[-1]["check_label"]),
            )
            return
        self._emit_pending_destructors()
        if self._exc_state.propagates_to_caller:
            self._current_block.terminator = self._default_exception_return()
        else:
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)

    def _is_stop_iteration_raise(self, stmt: HirRaise) -> bool:
        if stmt.expr is None:
            return False
        return self._raise_exception_name(stmt) == "StopIteration"

    def _raise_exception_name(self, stmt: HirRaise) -> str:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return expr.callee.name
        raise NotImplementedError("raise currently supports only built-in exception names")

    def _lower_try(self, stmt: HirTry):
        mf = self._current_func
        prev_exc_state = self._exc_state

        exc_flag = self._alloc_int64("exc_flag")
        exc_type = self._alloc_int64("exc_type")
        exc_message = self._alloc_str("exc_message")
        self._store_int64(exc_flag, 0, "exc_off")
        self._store_int64(exc_type, 0, "exc_type_none")
        self._store_empty_str(exc_message, "exc_message_empty")

        current_exc_state = ExceptionStateSlots(flag=exc_flag, type_id=exc_type, message=exc_message)
        self._exc_state = current_exc_state
        after_catch = mf.new_block("after_catch")
        check_block = mf.new_block("try_check")

        self._try_stack.append({"check_label": check_block.label})
        self._enter_scope()
        for s in stmt.body:
            if self._current_block.terminator is not None:
                break
            self._lower_stmt(s)
        self._leave_scope()
        self._try_stack.pop()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=check_block.label),
            )

        self._current_block = check_block
        if stmt.catch_clauses:
            self._emit_catch_dispatch(stmt, current_exc_state, after_catch, prev_exc_state)
        else:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=after_catch.label),
            )

        self._current_block = after_catch
        self._exc_state = prev_exc_state

    def _emit_catch_dispatch(
        self,
        stmt: HirTry,
        exc_state: ExceptionStateSlots,
        after_catch,
        outer_exc_state: ExceptionStateSlots | None,
    ) -> None:
        no_exception_block = after_catch
        dispatch_start = self._current_func.new_block("catch_dispatch")
        flag_value = self._load_int64(exc_state.flag, "exc_flag_value")
        has_exception = self._current_func.new_var("has_exception")
        has_exception.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_NE,
            dest=has_exception,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(kind="const", value=0),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_exception),
            rhs=MirOperand(kind="const", value=(dispatch_start.label, no_exception_block.label)),
        )

        self._current_block = dispatch_start
        exc_type_value = self._load_int64(exc_state.type_id, "exc_type_value")
        catch_blocks = [self._current_func.new_block(f"catch_{exc_type_name}") for exc_type_name, _, _ in stmt.catch_clauses]
        unmatched_block = self._current_func.new_block("catch_unmatched")
        self._emit_catch_type_checks(exc_type_value, stmt.catch_clauses, catch_blocks, unmatched_block)

        catch_decls = getattr(stmt, "_catch_decls", [])
        old_bindings: list[tuple[str, MirVar | None]] = []
        for index, (catch_block, (_, as_name, body)) in enumerate(zip(catch_blocks, stmt.catch_clauses)):
            self._current_block = catch_block
            saved_exc_state = self._exc_state
            self._exc_state = outer_exc_state
            try:
                if as_name:
                    catch_decl = catch_decls[index] if index < len(catch_decls) else None
                    old_bindings.append((as_name, self._var_map.get(as_name)))
                    self._bind_catch_as_name(as_name, catch_decl, exc_state)
                self._catch_exception_type_stack.append(exc_state)
                try:
                    self._enter_scope()
                    for s in body:
                        if self._current_block.terminator is not None:
                            break
                        self._lower_stmt(s)
                    self._leave_scope()
                finally:
                    self._catch_exception_type_stack.pop()
                if self._current_block.terminator is None:
                    self._current_block.terminator = MirInstr(
                        opcode=Opcode.BR,
                        lhs=MirOperand(kind="const", value=after_catch.label),
                    )
                if as_name:
                    name, old_binding = old_bindings.pop()
                    if old_binding is None:
                        self._var_map.pop(name, None)
                    else:
                        self._var_map[name] = old_binding
            finally:
                self._exc_state = saved_exc_state

        self._current_block = unmatched_block
        if outer_exc_state is not None and outer_exc_state.propagates_to_caller:
            exc_type_value = self._load_int64(exc_state.type_id, "unmatched_exc_type")
            exc_message_value = self._load_str(exc_state.message, "unmatched_exc_message")
            self._store_int64(outer_exc_state.flag, 1, "outer_exc_on")
            self._store_var_int64(outer_exc_state.type_id, exc_type_value)
            self._store_var(outer_exc_state.message, exc_message_value)
            self._emit_pending_destructors()
            self._current_block.terminator = self._default_exception_return()
        else:
            self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))

    def _bind_catch_as_name(self, as_name: str, catch_decl, exc_state: ExceptionStateSlots) -> None:
        record_type = HirUnresolvedType(name="ExceptionRecord")
        alloc = MirVar(name=f"%{as_name}_addr", type=record_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        exc_message_value = self._load_str(exc_state.message, f"{as_name}_message")
        message_slot = self._current_func.new_var(f"{as_name}_record_message_slot")
        message_slot.type = HirPrimitiveType(kind=PrimitiveKind.STR)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.GEP,
            dest=message_slot,
            lhs=MirOperand(kind="var", value=alloc),
            rhs=MirOperand(kind="const", value=0),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=exc_message_value),
            rhs=MirOperand(kind="var", value=message_slot),
        ))
        exc_type_value = self._load_int64(exc_state.type_id, f"{as_name}_type_id")
        type_slot = self._current_func.new_var(f"{as_name}_record_type_slot")
        type_slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.GEP,
            dest=type_slot,
            lhs=MirOperand(kind="var", value=alloc),
            rhs=MirOperand(kind="const", value=1),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=exc_type_value),
            rhs=MirOperand(kind="var", value=type_slot),
        ))
        self._var_map[as_name] = alloc
        if catch_decl is not None:
            catch_decl.resolved_type = record_type
            catch_decl._catch_message_slot = exc_state.message
            catch_decl._catch_type_id_slot = exc_state.type_id

    def _lower_bare_raise(self) -> None:
        if not self._catch_exception_type_stack:
            raise TypeError("bare raise is only valid inside catch")
        caught_state = self._catch_exception_type_stack[-1]
        exc_type_value = self._load_int64(caught_state.type_id, "bare_raise_exc_type")
        exc_message_value = self._load_str(caught_state.message, "bare_raise_exc_message")
        if self._exc_state is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            return

        self._store_int64(self._exc_state.flag, 1, "exc_on")
        self._store_var_int64(self._exc_state.type_id, exc_type_value)
        self._store_var(self._exc_state.message, exc_message_value)
        if self._try_stack:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=self._try_stack[-1]["check_label"]),
            )
            return
        self._emit_pending_destructors()
        if self._exc_state.propagates_to_caller:
            self._current_block.terminator = self._default_exception_return()
        else:
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)

    def _emit_exception_check_after_call(self) -> None:
        if not self._exc_state or self._current_block.terminator is not None:
            return

        mf = self._current_func
        flag_value = self._load_int64(self._exc_state.flag, "call_exc_flag")
        has_exception = mf.new_var("call_has_exception")
        has_exception.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_NE,
            dest=has_exception,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(kind="const", value=0),
        ))

        normal_block = mf.new_block("call_no_exception")
        cleanup_block = mf.new_block("call_exception_cleanup")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_exception),
            rhs=MirOperand(kind="const", value=(cleanup_block.label, normal_block.label)),
        )

        self._current_block = cleanup_block
        self._emit_current_scope_cleanups_for_exception()
        self._emit_module_global_init_rollback()
        if self._current_block.terminator is None:
            if self._try_stack:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=self._try_stack[-1]["check_label"]),
                )
            elif self._exc_state.propagates_to_caller:
                self._current_block.terminator = self._default_exception_return()
            else:
                self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)

        self._current_block = normal_block

    def _emit_current_scope_cleanups_for_exception(self) -> None:
        start = self._scope_stack[-1] if self._scope_stack else 0
        self._emit_cleanup_range(start, len(self._cleanup_vars))

    def _emit_catch_type_checks(self, exc_type_value: MirVar, catch_clauses, catch_blocks, unmatched_block) -> None:
        for index, ((caught_name, _, _), catch_block) in enumerate(zip(catch_clauses, catch_blocks)):
            if caught_name not in BUILTIN_EXCEPTIONS:
                raise NotImplementedError(f"catch currently supports only built-in exceptions, got {caught_name}")
            next_block = self._current_func.new_block(f"catch_check_{index + 1}") if index + 1 < len(catch_blocks) else unmatched_block
            match_var = self._catch_match_var(exc_type_value, caught_name)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=match_var),
                rhs=MirOperand(kind="const", value=(catch_block.label, next_block.label)),
            )
            if index + 1 < len(catch_blocks):
                self._current_block = next_block

    def _catch_match_var(self, exc_type_value: MirVar, caught_name: str) -> MirVar:
        if caught_name == "BaseException":
            match_var = self._current_func.new_var("catch_is_base")
            match_var.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_NE,
                dest=match_var,
                lhs=MirOperand(kind="var", value=exc_type_value),
                rhs=MirOperand(kind="const", value=0),
            ))
            return match_var

        matching_ids = [
            self._exception_type_id(name)
            for name in BUILTIN_EXCEPTIONS
            if exception_matches(name, caught_name)
        ]
        if len(matching_ids) == 1:
            return self._compare_exception_type(exc_type_value, matching_ids[0])
        result = self._current_func.new_var("catch_match")
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        result_slot = self._alloc_bool("catch_match_addr")
        self._store_bool(result_slot, 0, "catch_no")
        merge_block = self._current_func.new_block("catch_match_merge")
        for index, type_id in enumerate(matching_ids):
            set_block = self._current_func.new_block(f"catch_match_set_{index}")
            next_block = self._current_func.new_block(f"catch_match_next_{index}") if index + 1 < len(matching_ids) else merge_block
            is_match = self._compare_exception_type(exc_type_value, type_id)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(set_block.label, next_block.label)),
            )
            self._current_block = set_block
            self._store_bool(result_slot, 1, "catch_yes")
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=merge_block.label),
            )
            self._current_block = next_block
        self._current_block = merge_block
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=result,
            lhs=MirOperand(kind="var", value=result_slot),
        ))
        return result

    def _store_exception_payload(self, state: ExceptionStateSlots, stmt: HirRaise) -> None:
        self._store_int64(state.flag, 1, "exc_on")
        self._store_int64(state.type_id, self._exception_type_id(self._raise_exception_name(stmt)), "exc_type_value")
        message_var = self._raise_message_value(stmt)
        if message_var is None:
            self._store_empty_str(state.message, "exc_message_empty")
        else:
            self._store_var(state.message, message_var)

    def _raise_message_value(self, stmt: HirRaise) -> MirVar | None:
        expr = stmt.expr
        if not isinstance(expr, HirCall) or not isinstance(expr.callee, HirNameRef) or not expr.args:
            return None
        message, _ = self._lower_expr(expr.args[0])
        return message

    def _compare_exception_type(self, exc_type_value: MirVar, expected_type_id: int) -> MirVar:
        match_var = self._current_func.new_var("catch_is_type")
        match_var.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=match_var,
            lhs=MirOperand(kind="var", value=exc_type_value),
            rhs=MirOperand(kind="const", value=expected_type_id),
        ))
        return match_var

    def _exception_type_id(self, name: str) -> int:
        return builtin_exception_type_id(self._type_id, name)

    def _default_exception_return(self) -> MirInstr:
        return_type = getattr(self._current_func, "return_type", None)
        if return_type is None:
            return MirInstr(opcode=Opcode.RET_VOID)
        default_value = self._zero_value(self._current_func, return_type)
        return MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="var", value=default_value),
        )
