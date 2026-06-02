"""MIR lowering for class iterator-protocol for-loops."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirCrefLoadExpr,
    HirFor,
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.exception_abi import ExceptionStateSlots, append_exception_state_args
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class IteratorLoopLoweringMixin:
    """Lower `__iter__`/`__next__` loops with StopIteration termination."""

    def _lower_for_iterator_protocol(self, stmt: HirFor, iterable_type: HirType) -> None:
        if len(stmt.targets) != 1:
            raise TypeError("for over iterator protocol expects one target")
        iter_obj = self._lower_iterator_object(stmt.iterable, stmt._iterator_iter_func)
        value_type = self._iterator_next_value_type(stmt._iterator_next_func)
        self._lower_iterator_loop(
            stmt,
            iter_obj,
            stmt._iterator_next_func,
            [(stmt.targets[0], value_type, "value")],
        )

    def _lower_for_enumerate_iterator_protocol(self, stmt: HirFor, source_type: HirType) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(iterator protocol) expects two targets")
        iter_obj = self._lower_iterator_object(stmt.iterable.args[0], stmt._iterator_iter_func)
        value_type = self._iterator_next_value_type(stmt._iterator_next_func)
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_iterator_loop(
            stmt,
            iter_obj,
            stmt._iterator_next_func,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], value_type, "value"),
            ],
        )

    def _lower_iterator_object(self, iterable_expr, iter_method) -> MirVar:
        obj_var = self._lower_iterator_receiver(iterable_expr)
        result = self._current_func.new_var("iter_obj")
        result.type = iter_method.return_type
        self._emit_iterator_method_call(obj_var, iter_method, [], result, self._exc_state, check_after=True)
        return result

    def _lower_iterator_receiver(self, iterable_expr) -> MirVar:
        if isinstance(iterable_expr, HirCrefLoadExpr) and self._is_class_value_type(iterable_expr.resolved_type):
            ref_var, _ = self._lower_expr(iterable_expr.source)
            return ref_var
        obj_var, _ = self._lower_expr(iterable_expr)
        return obj_var

    def _is_class_value_type(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields

    def _lower_iterator_loop(
        self,
        stmt: HirFor,
        iter_obj: MirVar,
        next_method,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        mf = self._current_func
        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc

        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        idx_alloc = None
        if any(source == "index" for _, _, source in target_specs):
            idx_alloc = mf.new_var("iter_idx_addr")
            idx_alloc.type = int64_type
            self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc))
            zero = self._zero_value(mf, int64_type)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=idx_alloc),
            ))

        loop_block = mf.new_block("for_iter_next")
        body_block = mf.new_block("for_iter_body")
        step_block = mf.new_block("for_iter_step")
        merge_block = mf.new_block("for_iter_merge")
        self._loop_stack.append({"merge": merge_block.label, "continue": step_block.label})
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=loop_block.label),
        )

        self._current_block = loop_block
        next_state = self._alloc_iterator_exception_state()
        value_var = self._current_func.new_var("iter_next")
        value_var.type = self._iterator_next_value_type(next_method)
        self._store_int64(next_state.flag, 0, "iter_exc_off")
        self._store_int64(next_state.type_id, 0, "iter_exc_type_none")
        self._emit_iterator_method_call(iter_obj, next_method, [], value_var, next_state, check_after=False)
        self._emit_iterator_exception_dispatch(next_state, body_block, merge_block)

        self._current_block = body_block
        if idx_alloc is not None:
            idx_val = self._load_int64(idx_alloc, "iter_idx")
            for target_name, _, source in target_specs:
                if source == "index":
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=idx_val),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    ))
        for target_name, _, source in target_specs:
            if source == "value":
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=value_var),
                    rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                ))
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

        self._current_block = step_block
        if idx_alloc is not None:
            idx_val = self._load_int64(idx_alloc, "iter_idx")
            one = self._current_func.new_var("one")
            one.type = int64_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ADD,
                dest=one,
                lhs=MirOperand(kind="const", value=1, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            ))
            next_idx = self._current_func.new_var("iter_next_idx")
            next_idx.type = int64_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ADD,
                dest=next_idx,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(kind="var", value=one),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=next_idx),
                rhs=MirOperand(kind="var", value=idx_alloc),
            ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=loop_block.label),
        )

        self._current_block = merge_block
        self._loop_stack.pop()
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)

    def _alloc_iterator_exception_state(self) -> ExceptionStateSlots:
        return ExceptionStateSlots(
            flag=self._alloc_int64("iter_exc_flag"),
            type_id=self._alloc_int64("iter_exc_type"),
        )

    def _emit_iterator_exception_dispatch(self, state: ExceptionStateSlots, body_block, merge_block) -> None:
        flag_value = self._load_int64(state.flag, "iter_exc_flag_value")
        has_exception = self._current_func.new_var("iter_has_exception")
        has_exception.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_NE,
            dest=has_exception,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(kind="const", value=0),
        ))
        dispatch_block = self._current_func.new_block("for_iter_exception")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_exception),
            rhs=MirOperand(kind="const", value=(dispatch_block.label, body_block.label)),
        )

        self._current_block = dispatch_block
        exc_type_value = self._load_int64(state.type_id, "iter_exc_type_value")
        is_stop = self._compare_exception_type(exc_type_value, self._exception_type_id("StopIteration"))
        propagate_block = self._current_func.new_block("for_iter_propagate")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=is_stop),
            rhs=MirOperand(kind="const", value=(merge_block.label, propagate_block.label)),
        )

        self._current_block = propagate_block
        self._propagate_iterator_exception(state)

    def _propagate_iterator_exception(self, state: ExceptionStateSlots) -> None:
        if self._exc_state is not None:
            exc_type_value = self._load_int64(state.type_id, "iter_propagate_type")
            self._store_int64(self._exc_state.flag, 1, "iter_outer_exc_on")
            self._store_var_int64(self._exc_state.type_id, exc_type_value)
            self._emit_current_scope_cleanups_for_exception()
            if self._try_stack:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=self._try_stack[-1]["check_label"]),
                )
            elif self._exc_state.propagates_to_caller:
                self._current_block.terminator = self._default_exception_return()
            else:
                self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            return
        self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)

    def _emit_iterator_method_call(
        self,
        obj_var: MirVar,
        method,
        args: list[MirVar],
        result: MirVar,
        exc_state: ExceptionStateSlots | None,
        *,
        check_after: bool,
    ) -> None:
        if self._is_vref_type(obj_var.type):
            meta = {"method": method, "args": args}
            if exc_state is not None:
                meta["exception_state"] = exc_state
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=result,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value=meta),
            ))
            if check_after and exc_state is not None:
                self._emit_exception_check_after_call()
            return

        lowered_args = [obj_var, *args]
        mangled = self._mangle_method_name(method)
        uses_exception_abi = self._should_use_exception_abi_for_call(method, mangled)
        if uses_exception_abi:
            append_exception_state_args(lowered_args, exc_state)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL,
            dest=result,
            lhs=MirOperand(kind="const", value=mangled),
            rhs=MirOperand(kind="const", value=lowered_args),
        ))
        if check_after and uses_exception_abi:
            self._emit_exception_check_after_call()

    def _iterator_next_value_type(self, next_method):
        return self._canonical_type(next_method.return_type) if next_method.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    def _is_vref_type(self, typ) -> bool:
        from cyc.hir.nodes import HirVrefType

        return isinstance(self._canonical_type(typ), HirVrefType)
