"""Clean up the exception payload and construct the user exception object."""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import (
    HirCall,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirPrimitiveType,
    HirRaise,
    HirRefType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.eh import MirEndCatchInstr
from cyc.mir.exception_abi import builtin_exception_type_id
from cyc.mir.exception_lowering_contract import ExceptionLoweringStateSlots
from cyc.mir.exception_lowering_host import ExceptionLoweringHost
from cyc.mir.ir import (
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)
from cyc.mir.lower_contract import mir_function_return_type

__all__: list[str] = ["ExceptionPayloadCleanupMixin"]


def _raise_expression(stmt: HirRaise) -> HirExpression:
    """Return the raise expression and reject bare raises that erroneously enter this lowering path."""

    expr = stmt.expr
    if expr is None:
        raise TypeError("exception value lowering requires a raise expression")
    return expr


class ExceptionPayloadCleanupMixin:
    """Handle payload destruction, raise value transfer, and exception default returns."""

    def _emit_exception_payload_dynamic_value_cleanup(
        self: ExceptionLoweringHost, payload_value: MirVar, type_value: MirVar
    ) -> None:
        class_names = self._exception_payload_class_names()
        if not class_names:
            return

        merge_block = self._current_func.new_block("payload_cleanup_done")
        for index, class_name in enumerate(class_names):
            cleanup_block = self._current_func.new_block(
                f"payload_cleanup_{class_name}"
            )
            next_block = (
                self._current_func.new_block(f"payload_cleanup_next_{index}")
                if index + 1 < len(class_names)
                else merge_block
            )
            is_match = self._compare_exception_type(
                type_value,
                self._type_id(HirUnresolvedType(name=class_name)),
            )
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(
                    kind="const", value=(cleanup_block.label, next_block.label)
                ),
            )

            self.activate_mir_block(cleanup_block)
            self._emit_exception_payload_value_cleanup(payload_value, class_name)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=merge_block.label),
            )
            self.activate_mir_block(next_block)

        self.activate_mir_block(merge_block)

    def _exception_payload_class_names(self: ExceptionLoweringHost) -> list[str]:
        return [
            class_name
            for class_name in self._class_fields
            if self._exception_class_matches(class_name, "BaseException")
        ]

    def _emit_exception_payload_slot_cleanup(
        self: ExceptionLoweringHost, payload_slot: MirVar, class_name: str | None
    ) -> None:
        if class_name is None:
            return
        payload = self._load_payload(payload_slot, "caught_exc_payload")
        self._emit_exception_payload_value_cleanup(payload, class_name)

    def _emit_exception_payload_value_cleanup(
        self: ExceptionLoweringHost, payload: MirVar, class_name: str | None
    ) -> None:
        if class_name is None:
            return
        payload.type = HirRefType(inner=HirUnresolvedType(name=class_name))
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DELETE_OBJECT,
                lhs=MirOperand(kind="var", value=payload),
                rhs=MirOperand(kind="const", value={"class_name": class_name}),
            )
        )

    def _caught_payload_class_name(
        self: ExceptionLoweringHost, caught_name: str
    ) -> str | None:
        if caught_name in self._class_fields:
            return caught_name
        return None

    def _emit_exception_payload_cleanup_before_trap(
        self: ExceptionLoweringHost,
        exc_state: ExceptionLoweringStateSlots,
    ) -> None:
        self._emit_caught_exception_payload_cleanup(exc_state)

    def _emit_finally_override_exception_cleanup(self: ExceptionLoweringHost) -> None:
        if (
            not self._finally_pending_exception_stack
            or self._current_block.terminator is not None
        ):
            return
        exc_state = self._finally_pending_exception_stack[-1]
        if exc_state is None:
            return

        flag_value = self._load_exception_state_flag(
            exc_state, "finally_override_exc_flag"
        )
        has_exception = self._current_func.new_var("finally_override_has_exception")
        has_exception.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_NE,
                dest=has_exception,
                lhs=MirOperand(kind="var", value=flag_value),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        cleanup_block = self._current_func.new_block("finally_override_payload_cleanup")
        done_block = self._current_func.new_block("finally_override_payload_done")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_exception),
            rhs=MirOperand(kind="const", value=(cleanup_block.label, done_block.label)),
        )

        self.activate_mir_block(cleanup_block)
        self._emit_caught_exception_payload_cleanup(exc_state)
        self._clear_exception_state(exc_state)
        cleanup_exit_block = self._current_block
        if cleanup_exit_block.terminator is None:
            cleanup_exit_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=done_block.label),
            )
        self.activate_mir_block(done_block)

    def _emit_zero_cost_finally_override_exception_cleanup(
        self: ExceptionLoweringHost,
    ) -> None:
        """End the exception a ``finally`` body runs for before a statement leaves the body.

        From here to the end of the statement the exception no longer exists: what the
        statement raises goes past the ``try`` statement, see
        ``_active_zero_cost_eh_regions``. Ending the same exception again does nothing.
        """
        if (
            not self._uses_zero_cost_exceptions()
            or not self._zero_cost_finally_pending_exception_stack
            or self._current_block.terminator is not None
        ):
            return
        pending_exception = self._zero_cost_finally_pending_exception_stack[-1]
        if (
            pending_exception is None
            or pending_exception is self._zero_cost_finally_ended_exception
        ):
            return
        self._emit_exception_payload_dynamic_value_cleanup(
            pending_exception.payload,
            pending_exception.type_id,
        )
        self._current_block.instructions.append(MirEndCatchInstr())
        self.set_zero_cost_finally_ended_exception(pending_exception)

    def _raise_message_value(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> MirVar | None:
        expr = stmt.expr
        if (
            not isinstance(expr, HirCall)
            or not isinstance(expr.callee, HirNameRef)
            or not expr.args
        ):
            return None
        message, _ = self._lower_expr(expr.args[0])
        return message

    def _is_user_exception_raise(self: ExceptionLoweringHost, stmt: HirRaise) -> bool:
        expr = stmt.expr
        if (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name not in BUILTIN_EXCEPTIONS
            and expr.callee.name in self._class_fields
        ):
            return True
        return (
            isinstance(expr, HirNameRef)
            and expr.name not in BUILTIN_EXCEPTIONS
            and expr.name in self._class_fields
        )

    def _is_builtin_exception_raise(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> bool:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name in BUILTIN_EXCEPTIONS
        return (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name in BUILTIN_EXCEPTIONS
        )

    def _is_user_exception_object_raise(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> bool:
        return stmt.raise_metadata.object_class_name is not None

    def _lower_user_exception_object_raise(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> None:
        class_name = stmt.raise_metadata.object_class_name
        mode = stmt.raise_metadata.object_mode
        if class_name is None or mode is None:
            raise TypeError("user exception object raise is missing lowering metadata")
        expr = _raise_expression(stmt)
        if mode == "ref":
            obj, _ = self._lower_expr(expr)
        else:
            obj = self._current_func.new_var("exception_obj")
            obj.type = HirRefType(inner=HirUnresolvedType(name=class_name))
            source = (
                self._raise_cref_value_source(stmt)
                if mode == "cref"
                else self._raise_value_source(stmt)
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.NEW_OBJECT,
                    dest=obj,
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "class_name": class_name,
                            "copy_from": source,
                            "ctor": None,
                        },
                    ),
                )
            )
        obj.type = HirRefType(inner=HirUnresolvedType(name=class_name))
        exc_state = self._exc_state
        if exc_state is None:
            raise RuntimeError("exception lowering state is not initialized")
        self._store_user_exception_object_state(exc_state, class_name, obj)

    def _raise_value_source(self: ExceptionLoweringHost, stmt: HirRaise) -> MirVar:
        expr = _raise_expression(stmt)
        if self._is_lowerable_lvalue_expr(expr):
            source = self._lower_lvalue_addr(expr)
            if isinstance(expr, HirNameRef):
                self._discard_class_cleanup_for_name(expr.name)
                if self._zero_cost_try_transferred_class_cleanup_stack:
                    self._zero_cost_try_transferred_class_cleanup_stack[-1].add(
                        expr.name
                    )
            else:
                self._discard_class_cleanup_for_var(source)
                source_name = source.name
                if self._zero_cost_try_transferred_class_cleanup_stack:
                    self._zero_cost_try_transferred_class_cleanup_stack[-1].add(
                        source_name
                    )
            return source
        source, _ = self._lower_expr(expr)
        self._discard_class_cleanup_for_var(source)
        source_name = source.name
        if self._zero_cost_try_transferred_class_cleanup_stack:
            self._zero_cost_try_transferred_class_cleanup_stack[-1].add(source_name)
        return source

    def _raise_cref_value_source(self: ExceptionLoweringHost, stmt: HirRaise) -> MirVar:
        source_ref, _ = self._lower_expr(_raise_expression(stmt))
        return source_ref

    def _lower_user_exception_raise(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> None:
        expr = stmt.expr
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            class_name = expr.callee.name
            ctor = expr.resolved_ctor
            if ctor is not None and not isinstance(ctor, HirFunction):
                raise TypeError("resolved exception constructor must be a function")
            ctor_call = expr
        elif isinstance(expr, HirNameRef):
            class_name = expr.name
            ctor = expr.resolved_exception_constructor
            if ctor is not None and not isinstance(ctor, HirFunction):
                raise TypeError("resolved exception constructor must be a function")
            ctor_call = HirCall(callee=HirNameRef(name=class_name), args=[], kwargs={})
        else:
            raise NotImplementedError(
                "user exception raise requires class constructor call or class name"
            )
        args = self._lower_constructor_arg_exprs(ctor, ctor_call)
        obj = self._current_func.new_var("exception_obj")
        obj.type = HirRefType(inner=HirUnresolvedType(name=class_name))
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.NEW_OBJECT,
                dest=obj,
                rhs=MirOperand(
                    kind="const",
                    value={
                        "class_name": class_name,
                        "args": args,
                        "ctor": ctor,
                    },
                ),
            )
        )
        exc_state = self._exc_state
        if exc_state is None:
            raise RuntimeError("exception lowering state is not initialized")
        self._store_user_exception_object_state(exc_state, class_name, obj)

    def _compare_exception_type(
        self: ExceptionLoweringHost, exc_type_value: MirVar, expected_type_id: int
    ) -> MirVar:
        match_var = self._current_func.new_var("except_is_type")
        match_var.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=match_var,
                lhs=MirOperand(kind="var", value=exc_type_value),
                rhs=MirOperand(kind="const", value=expected_type_id),
            )
        )
        return match_var

    def _exception_type_id(self: ExceptionLoweringHost, name: str) -> int:
        return builtin_exception_type_id(self._type_id, name)

    def _default_exception_return(self: ExceptionLoweringHost) -> MirInstr:
        return_type = mir_function_return_type(self._current_func)
        if return_type is None:
            return MirInstr(opcode=Opcode.RET_VOID)
        default_value = self._zero_value(self._current_func, return_type)
        return MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="var", value=default_value),
        )
