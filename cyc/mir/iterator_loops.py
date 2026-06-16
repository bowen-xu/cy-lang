"""MIR lowering for class iterator-protocol for-loops."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirCrefLoadExpr,
    HirFor,
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    HirUrefType,
    PrimitiveKind,
)
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirBeginCatchInstr,
    MirBuildStrValueInstr,
    MirCatchClause,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirEndCatchInstr,
    MirLandingPad,
    MirRethrowTerminator,
    build_iterator_next_eh_layout,
)
from cyc.mir.exception_abi import (
    ExceptionStateSlots,
    append_exception_state_args,
    exception_state_values,
    uses_explicit_exception_state_abi,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class IteratorLoopLoweringMixin:
    """Lower `__iter__`/`__next__` loops with StopIteration termination."""

    def _lower_for_iterator_protocol(self, stmt: HirFor, iterable_type: HirType) -> None:
        iter_obj = self._lower_iterator_object(stmt.iterable, stmt._iterator_iter_func)
        value_type = self._iterator_next_value_type(stmt._iterator_next_func)
        self._lower_iterator_loop(
            stmt,
            iter_obj,
            stmt._iterator_next_func,
            self._loop_value_target_specs(stmt.targets, value_type, "for over iterator protocol expects one target or tuple-arity targets"),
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
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=loop_block.label),
        )

        self._current_block = loop_block
        value_var = self._current_func.new_var("iter_next")
        value_var.type = self._iterator_next_value_type(next_method)
        if self._iterator_next_uses_zero_cost(iter_obj, next_method):
            self._emit_zero_cost_iterator_next(iter_obj, next_method, value_var, body_block, merge_block)
        else:
            next_state = self._alloc_iterator_exception_state()
            self._store_inactive_exception_state(
                next_state,
                flag_name="iter_exc_off",
                type_name="iter_exc_type_none",
                message_name="iter_exc_message_empty",
            )
            if self._iterator_next_needs_explicit_state_clean_bridge(next_method):
                self._emit_explicit_state_clean_iterator_next(
                    iter_obj,
                    next_method,
                    value_var,
                    next_state,
                    body_block,
                    merge_block,
                )
            else:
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
        self._store_loop_value_targets(
            target_specs,
            target_allocs,
            value_var,
            self._iterator_next_value_type(next_method),
        )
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

    def _iterator_next_uses_zero_cost(self, iter_obj: MirVar, next_method) -> bool:
        if not self._uses_zero_cost_exceptions():
            return False
        if self._exc_state is not None:
            return False
        mangled = self._mangle_method_name(next_method)
        if self._is_vref_type(iter_obj.type):
            return not self._call_site_should_use_explicit_exception_abi(next_method, mangled)
        return not self._call_site_should_use_explicit_exception_abi(next_method, mangled)

    def _iterator_next_needs_explicit_state_clean_bridge(self, next_method) -> bool:
        if self._exc_state is None:
            return False
        mangled = self._mangle_method_name(next_method)
        if self._call_site_should_use_explicit_exception_abi(next_method, mangled):
            return False
        return self._function_may_unwind_in_zero_cost_context(next_method, set())

    def _emit_explicit_state_clean_iterator_next(
        self,
        iter_obj: MirVar,
        next_method,
        value_var: MirVar,
        state: ExceptionStateSlots,
        body_block,
        merge_block,
    ) -> None:
        mf = self._current_func
        landing_block = mf.new_block("clean_iter_next_exception_landing")
        landing_pad = MirLandingPad(
            label=landing_block.label,
            cleanup=True,
            catches=[MirCatchClause(type_name=None, type_id=None, target_label=landing_block.label)],
        )
        landing_pad.result = MirVar(name=f"%{landing_block.label}_lp")
        mf.locals.append(landing_pad.result)
        mf.landing_blocks[landing_block.label] = landing_pad
        if mf.personality is None:
            mf.personality = DEFAULT_EH_PERSONALITY

        if self._is_vref_type(iter_obj.type):
            target_type = self._canonical_type(iter_obj.type).inner
            raw_obj = self._current_func.new_var("vref_obj")
            raw_obj.type = HirUrefType()
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=raw_obj,
                lhs=MirOperand(kind="var", value=iter_obj),
                rhs=MirOperand(kind="const", value={"extract_raw_object": True}),
            ))
            fn_var = self._current_func.new_var("vref_fn")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=fn_var,
                lhs=MirOperand(kind="var", value=iter_obj),
                rhs=MirOperand(kind="const", value={
                    "extract_method_ptr": True,
                    "method": next_method,
                    "target_type": target_type,
                    "vref_abi": "clean",
                }),
            ))
            self._emit_call_or_invoke(
                callee=MirOperand(kind="var", value=fn_var),
                args=[raw_obj],
                dest=value_var,
                return_type=value_var.type,
                unwind_label=landing_block.label,
            )
        else:
            mangled = self._mangle_method_name(next_method)
            self._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=mangled),
                args=[iter_obj],
                dest=value_var,
                return_type=value_var.type,
                unwind_label=landing_block.label,
            )
        normal_block = self._current_block
        exception_check_block = mf.new_block("clean_iter_next_exception_check")

        caught_exception = mf.new_var(f"{landing_block.label}_exception")
        caught_exception.type = HirUrefType()
        type_id = mf.new_var(f"{landing_block.label}_type")
        type_id.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        message_ptr = mf.new_var(f"{landing_block.label}_message_ptr")
        message_ptr.type = HirUrefType()
        message_len = mf.new_var(f"{landing_block.label}_message_len")
        message_len.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        payload = mf.new_var(f"{landing_block.label}_payload")
        payload.type = HirUrefType()
        message = mf.new_var(f"{landing_block.label}_message")
        message.type = HirPrimitiveType(kind=PrimitiveKind.STR)
        mf.locals.extend([caught_exception, type_id, message_ptr, message_len, payload, message])

        self._current_block = landing_block
        landing_block.instructions.extend([
            MirBeginCatchInstr(landing_pad=landing_pad.result, dest=caught_exception),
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
            MirBuildStrValueInstr(ptr=message_ptr, length=message_len, dest=message),
        ])
        self._store_exception_values(
            state,
            exception_state_values(
                type_id=type_id,
                message=message,
                payload=payload,
                payload_class_name=None,
            ),
            flag_name="clean_iter_next_exc_on",
        )
        landing_block.instructions.append(MirEndCatchInstr())
        landing_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=exception_check_block.label),
        )

        self._current_block = normal_block
        self._emit_iterator_exception_dispatch(state, body_block, merge_block)

        self._current_block = exception_check_block
        self._emit_iterator_exception_only_dispatch(state, merge_block)

    def _emit_zero_cost_iterator_next(
        self,
        iter_obj: MirVar,
        next_method,
        value_var: MirVar,
        body_block,
        merge_block,
    ) -> None:
        mf = self._current_func
        layout = build_iterator_next_eh_layout(
            mf,
            name_prefix="for_iter_next_eh",
            stop_type_id=self._exception_type_id("StopIteration"),
        )
        unmatched_unwind = self._active_zero_cost_unwind_label()
        if unmatched_unwind is not None:
            unmatched_unwind = self._zero_cost_scope_cleanup_rethrow_unwind_label(unmatched_unwind)
        elif self._zero_cost_function_needs_cleanup():
            unmatched_unwind = self._zero_cost_function_cleanup_unwind_label(force=True)
        with self._zero_cost_eh_region(layout.region):
            self._emit_zero_cost_iterator_next_call(
                iter_obj,
                next_method,
                value_var,
                unwind_label=layout.region.landing_label,
            )
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=body_block.label),
            )

        self._current_block = layout.stop_block
        self._current_block.instructions.append(MirEndCatchInstr())
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=merge_block.label),
        )

        self._current_block = layout.unmatched_block
        self._current_block.terminator = MirRethrowTerminator(
            caught_exception=layout.landing_sequence.caught_exception,
            unwind_label=unmatched_unwind,
        )

    def _emit_zero_cost_iterator_next_call(
        self,
        iter_obj: MirVar,
        next_method,
        value_var: MirVar,
        *,
        unwind_label: str,
    ) -> None:
        if self._is_vref_type(iter_obj.type):
            self._emit_zero_cost_vref_iterator_next_call(
                iter_obj,
                next_method,
                value_var,
                unwind_label=unwind_label,
            )
            return
        lowered_args = [iter_obj]
        mangled = self._mangle_method_name(next_method)
        self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=value_var,
            return_type=value_var.type,
            unwind_label=unwind_label,
        )

    def _emit_zero_cost_vref_iterator_next_call(
        self,
        iter_obj: MirVar,
        next_method,
        value_var: MirVar,
        *,
        unwind_label: str,
    ) -> None:
        target_type = self._canonical_type(iter_obj.type).inner
        raw_obj = self._current_func.new_var("vref_obj")
        raw_obj.type = HirUrefType()
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VREF_CALL,
            dest=raw_obj,
            lhs=MirOperand(kind="var", value=iter_obj),
            rhs=MirOperand(kind="const", value={"extract_raw_object": True}),
        ))
        fn_var = self._current_func.new_var("vref_fn")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VREF_CALL,
            dest=fn_var,
            lhs=MirOperand(kind="var", value=iter_obj),
            rhs=MirOperand(kind="const", value={
                "extract_method_ptr": True,
                "method": next_method,
                "target_type": target_type,
                "vref_abi": "clean",
            }),
        ))
        self._emit_zero_cost_invoke_call(
            callee=MirOperand(kind="var", value=fn_var),
            args=[raw_obj],
            dest=value_var,
            return_type=value_var.type,
            unwind_label=unwind_label,
        )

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
            current_uses_explicit_abi = (
                self._current_func is not None
                and uses_explicit_exception_state_abi(self._current_func)
            )
            if self._iterator_vref_call_uses_clean_abi(method):
                if current_uses_explicit_abi and exc_state is not None and check_after:
                    self._emit_explicit_state_clean_vref_iterator_method_invoke(
                        obj_var,
                        method,
                        args,
                        result,
                        exc_state,
                    )
                    return
                if self._emit_clean_vref_iterator_method_invoke(obj_var, method, args, result):
                    return
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.VREF_CALL,
                    dest=result,
                    lhs=MirOperand(kind="var", value=obj_var),
                    rhs=MirOperand(kind="const", value={
                        "method": method,
                        "args": args,
                        "target_type": self._canonical_type(obj_var.type).inner,
                        "vref_abi": "clean",
                    }),
                ))
                return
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
        uses_exception_abi = self._call_site_should_use_explicit_exception_abi(method, mangled)
        legacy_bridge_state = None
        if uses_exception_abi:
            if exc_state is None:
                legacy_bridge_state = self._prepare_zero_cost_legacy_call_bridge(
                    method,
                    mangled,
                    lowered_args,
                )
            else:
                append_exception_state_args(lowered_args, exc_state)
        elif exc_state is not None and check_after and self._function_may_unwind_in_zero_cost_context(method, set()):
            self._emit_call_with_explicit_state_clean_bridge(
                callee=MirOperand(kind="const", value=mangled),
                args=lowered_args,
                dest=result,
                return_type=result.type,
                state=exc_state,
            )
            return
        emitted_invoke = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=result,
            return_type=result.type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(method, uses_exception_abi),
        )
        if legacy_bridge_state is not None:
            self._emit_zero_cost_legacy_call_exception_bridge(legacy_bridge_state)
        elif check_after and uses_exception_abi and not emitted_invoke:
            self._emit_exception_check_after_call()

    def _iterator_vref_call_uses_clean_abi(self, method) -> bool:
        current_uses_explicit_abi = (
            self._current_func is not None
            and uses_explicit_exception_state_abi(self._current_func)
        )
        if not self._uses_zero_cost_exceptions() and not current_uses_explicit_abi:
            return False
        return method is not None

    def _emit_explicit_state_clean_vref_iterator_method_invoke(
        self,
        obj_var: MirVar,
        method,
        args: list[MirVar],
        result: MirVar,
        state: ExceptionStateSlots,
    ) -> None:
        target_type = self._canonical_type(obj_var.type).inner
        raw_obj = self._current_func.new_var("vref_obj")
        raw_obj.type = HirUrefType()
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VREF_CALL,
            dest=raw_obj,
            lhs=MirOperand(kind="var", value=obj_var),
            rhs=MirOperand(kind="const", value={"extract_raw_object": True}),
        ))
        fn_var = self._current_func.new_var("vref_fn")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VREF_CALL,
            dest=fn_var,
            lhs=MirOperand(kind="var", value=obj_var),
            rhs=MirOperand(kind="const", value={
                "extract_method_ptr": True,
                "method": method,
                "target_type": target_type,
                "vref_abi": "clean",
            }),
        ))
        self._emit_call_with_explicit_state_clean_bridge(
            callee=MirOperand(kind="var", value=fn_var),
            args=[raw_obj, *args],
            dest=result,
            return_type=result.type,
            state=state,
        )

    def _emit_clean_vref_iterator_method_invoke(
        self,
        obj_var: MirVar,
        method,
        args: list[MirVar],
        result: MirVar,
    ) -> bool:
        active_unwind_label = self._active_zero_cost_call_unwind_label()
        cleanup_unwind_label = None
        if active_unwind_label is None and self._zero_cost_function_needs_cleanup():
            cleanup_unwind_label = self._zero_cost_function_cleanup_unwind_label(force=True)
        unwind_label = active_unwind_label or cleanup_unwind_label
        if unwind_label is None:
            return False
        target_type = self._canonical_type(obj_var.type).inner
        raw_obj = self._current_func.new_var("vref_obj")
        raw_obj.type = HirUrefType()
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VREF_CALL,
            dest=raw_obj,
            lhs=MirOperand(kind="var", value=obj_var),
            rhs=MirOperand(kind="const", value={"extract_raw_object": True}),
        ))
        fn_var = self._current_func.new_var("vref_fn")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VREF_CALL,
            dest=fn_var,
            lhs=MirOperand(kind="var", value=obj_var),
            rhs=MirOperand(kind="const", value={
                "extract_method_ptr": True,
                "method": method,
                "target_type": target_type,
                "vref_abi": "clean",
            }),
        ))
        self._emit_zero_cost_invoke_call(
            callee=MirOperand(kind="var", value=fn_var),
            args=[raw_obj, *args],
            dest=result,
            return_type=result.type,
            unwind_label=unwind_label,
        )
        return True

    def _iterator_next_value_type(self, next_method):
        return self._canonical_type(next_method.return_type) if next_method.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    def _is_vref_type(self, typ) -> bool:
        from cyc.hir.nodes import HirVrefType

        return isinstance(self._canonical_type(typ), HirVrefType)
