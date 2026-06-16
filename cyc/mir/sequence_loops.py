"""MIR lowering for class sequence-protocol for-loops."""

from __future__ import annotations

from cyc.hir.nodes import HirCrefType, HirFor, HirPrimitiveType, HirRefType, HirType, HirUnresolvedType, HirUrefType, HirVrefType, PrimitiveKind
from cyc.mir.exception_abi import uses_explicit_exception_state_abi
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class SequenceLoopLoweringMixin:
    """Lower `__len__`/`__getitem__` sequence-protocol loops."""

    def _lower_for_sequence_protocol(self, stmt: HirFor, iterable_type):
        len_method = stmt._sequence_len_func
        getitem_method = stmt._sequence_getitem_func
        receiver = getattr(stmt, "_cref_protocol_receiver", stmt.iterable)
        obj_var, _ = self._lower_expr(receiver)
        len_var = self._emit_sequence_protocol_len(obj_var, len_method)
        value_type = self._sequence_protocol_item_type(getitem_method)
        self._lower_sequence_protocol_index_loop(
            stmt,
            obj_var,
            len_var,
            getitem_method,
            self._loop_value_target_specs(stmt.targets, value_type, "for over sequence protocol expects one target or tuple-arity targets"),
        )

    def _lower_for_enumerate_sequence_protocol(self, stmt: HirFor, iterable_type):
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(sequence protocol) expects two targets")
        len_method = stmt._sequence_len_func
        getitem_method = stmt._sequence_getitem_func
        receiver = getattr(stmt, "_cref_protocol_receiver", stmt.iterable.args[0])
        obj_var, _ = self._lower_expr(receiver)
        len_var = self._emit_sequence_protocol_len(obj_var, len_method)
        value_type = self._sequence_protocol_item_type(getitem_method)
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_sequence_protocol_index_loop(
            stmt,
            obj_var,
            len_var,
            getitem_method,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], value_type, "value"),
            ],
        )

    def _lower_sequence_protocol_index_loop(self, stmt: HirFor, obj_var: MirVar, len_var: MirVar, getitem_method, target_specs: list[tuple[str, HirType, str]]):
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc

        idx_alloc = mf.new_var("seq_idx_addr")
        idx_alloc.type = int64_type
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc))
        zero = self._zero_value(mf, int64_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=zero),
            rhs=MirOperand(kind='var', value=idx_alloc),
        ))

        cond_block = mf.new_block("for_seq_cond")
        body_block = mf.new_block("for_seq_body")
        step_block = mf.new_block("for_seq_step")
        merge_block = mf.new_block("for_seq_merge")
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = cond_block
        idx_val = mf.new_var("seq_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=idx_val,
            lhs=MirOperand(kind='var', value=idx_alloc),
        ))
        cond_val = mf.new_var("seq_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_LT,
            dest=cond_val,
            lhs=MirOperand(kind='var', value=idx_val),
            rhs=MirOperand(kind='var', value=len_var),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind='var', value=cond_val),
            rhs=MirOperand(kind='const', value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block
        for target_name, _, source in target_specs:
            if source == "index":
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=idx_val),
                    rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                ))
        value_type = self._sequence_protocol_item_type(getitem_method)
        value_var = self._emit_sequence_protocol_getitem(obj_var, idx_val, getitem_method, value_type)
        self._store_loop_value_targets(target_specs, target_allocs, value_var, value_type)
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind='const', value=step_block.label),
            )

        self._current_block = step_block
        step_idx = mf.new_var("seq_idx")
        step_idx.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=step_idx,
            lhs=MirOperand(kind='var', value=idx_alloc),
        ))
        one = mf.new_var("one")
        one.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=one,
            lhs=MirOperand(kind='const', value=1, type=int64_type),
            rhs=MirOperand(kind='const', value=0, type=int64_type),
        ))
        next_idx = mf.new_var("seq_next_idx")
        next_idx.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=next_idx,
            lhs=MirOperand(kind='var', value=step_idx),
            rhs=MirOperand(kind='var', value=one),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=next_idx),
            rhs=MirOperand(kind='var', value=idx_alloc),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = merge_block
        self._loop_stack.pop()
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)

    def _emit_sequence_protocol_len(self, obj_var: MirVar, len_method) -> MirVar:
        result = self._current_func.new_var("seq_len")
        result.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._emit_sequence_protocol_method_call(obj_var, len_method, [], result)
        return result

    def _emit_sequence_protocol_getitem(self, obj_var: MirVar, idx_var: MirVar, getitem_method, value_type: HirType) -> MirVar:
        raw_type = self._canonical_type(getitem_method.return_type) if getitem_method.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        result = self._current_func.new_var("seq_item")
        result.type = raw_type
        self._emit_sequence_protocol_method_call(obj_var, getitem_method, [idx_var], result)
        if isinstance(raw_type, (HirRefType, HirCrefType)):
            loaded = self._current_func.new_var("seq_item_load")
            loaded.type = value_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded,
                lhs=MirOperand(kind="var", value=result),
            ))
            return loaded
        return result

    def _emit_sequence_protocol_getitem_addr(self, obj_var: MirVar, idx_var: MirVar, getitem_method) -> MirVar | None:
        raw_type = self._canonical_type(getitem_method.return_type) if getitem_method.return_type else None
        if not isinstance(raw_type, (HirRefType, HirCrefType)):
            return None
        result = self._current_func.new_var("seq_item_ref")
        result.type = raw_type
        self._emit_sequence_protocol_method_call(obj_var, getitem_method, [idx_var], result)
        return result

    def _sequence_protocol_item_type(self, getitem_method) -> HirType:
        raw_type = self._canonical_type(getitem_method.return_type) if getitem_method.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        if isinstance(raw_type, (HirRefType, HirCrefType)):
            return self._canonical_type(raw_type.inner)
        return raw_type

    def _emit_sequence_protocol_method_call(self, obj_var: MirVar, method, args: list[MirVar], result: MirVar) -> None:
        if isinstance(self._canonical_type(obj_var.type), HirVrefType):
            current_uses_explicit_abi = (
                self._current_func is not None
                and uses_explicit_exception_state_abi(self._current_func)
            )
            if self._sequence_vref_call_uses_clean_abi(method):
                if current_uses_explicit_abi and self._exc_state is not None:
                    self._emit_explicit_state_clean_vref_sequence_method_invoke(
                        obj_var,
                        method,
                        args,
                        result,
                    )
                    return
                if self._emit_clean_vref_sequence_method_invoke(obj_var, method, args, result):
                    return
                meta = {
                    "method": method,
                    "args": args,
                    "target_type": self._canonical_type(obj_var.type).inner,
                    "vref_abi": "clean",
                }
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.VREF_CALL,
                    dest=result,
                    lhs=MirOperand(kind='var', value=obj_var),
                    rhs=MirOperand(kind='const', value=meta),
                ))
                return
            uses_exception_abi = current_uses_explicit_abi and self._exc_state is not None
            meta = {
                "method": method,
                "args": args,
            }
            if uses_exception_abi:
                meta["exception_state"] = self._exc_state
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=result,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value=meta),
            ))
            if uses_exception_abi:
                self._emit_exception_check_after_call()
            return
        lowered_args = [obj_var, *args]
        mangled = self._mangle_method_name(method)
        legacy_bridge_state = self._prepare_zero_cost_legacy_call_bridge(
            method,
            mangled,
            lowered_args,
        )
        if legacy_bridge_state is not None:
            self._emit_call_with_zero_cost_legacy_bridge(
                callee=MirOperand(kind='const', value=mangled),
                args=lowered_args,
                dest=result,
                return_type=result.type,
                state=legacy_bridge_state,
            )
            return
        explicit_clean_bridge_state = getattr(
            self,
            "_prepare_explicit_state_clean_call_bridge",
            lambda _func: None,
        )(method)
        if explicit_clean_bridge_state is not None:
            self._emit_call_with_explicit_state_clean_bridge(
                callee=MirOperand(kind='const', value=mangled),
                args=lowered_args,
                dest=result,
                return_type=result.type,
                state=explicit_clean_bridge_state,
            )
            return
        uses_exception_abi = self._append_exception_abi_args_for_call(method, mangled, lowered_args)
        emitted_invoke = self._emit_call_or_invoke(
            callee=MirOperand(kind='const', value=mangled),
            args=lowered_args,
            dest=result,
            return_type=result.type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(method, uses_exception_abi),
        )
        if uses_exception_abi and not emitted_invoke:
            self._emit_exception_check_after_call()

    def _emit_explicit_state_clean_vref_sequence_method_invoke(
        self,
        obj_var: MirVar,
        method,
        args: list[MirVar],
        result: MirVar,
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
            state=self._exc_state,
        )

    def _sequence_vref_call_uses_clean_abi(self, method) -> bool:
        current_uses_explicit_abi = (
            self._current_func is not None
            and uses_explicit_exception_state_abi(self._current_func)
        )
        if not self._uses_zero_cost_exceptions() and not current_uses_explicit_abi:
            return False
        return method is not None

    def _emit_clean_vref_sequence_method_invoke(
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

    def _mangle_method_name(self, method) -> str:
        owner_cls_name = getattr(method, '_owner_class_name', None)
        if owner_cls_name is None and method.params:
            self_type = method.params[0].type_annotation
            if isinstance(self_type, HirUnresolvedType):
                owner_cls_name = self_type.name
        if owner_cls_name and not method.name.startswith(f"{owner_cls_name}__"):
            return f"{owner_cls_name}__{method.name}"
        return method.name
