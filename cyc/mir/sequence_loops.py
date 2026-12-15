"""MIR lowering for class sequence protocol for-loops."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.hir.nodes import (
    HirCall,
    HirCrefType,
    HirFor,
    HirFunction,
    HirFuncType,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUnresolvedType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.mir.call_class_snapshots import (
    CallClassSnapshotHost,
    release_call_class_arg_snapshots,
    snapshot_by_value_class_arg,
)
from cyc.mir.exception_context import CleanVrefInvokeMixin
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.exception_lowering_host import ExceptionLoweringHost
else:

    class ExceptionLoweringHost:
        """No-op runtime host; the static contract applies only during type checking."""

__all__: list[str] = ["SequenceLoopLoweringMixin"]


if TYPE_CHECKING:

    class _SequenceLoopHost(ExceptionLoweringHost, Protocol):
        """Declare the host contract consumed by the sequence protocol fragment."""

        @property
        @override
        def _current_func(self) -> MirFunction: ...
        @_current_func.setter
        def _current_func(self, value: MirFunction) -> None: ...
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        @property
        @override
        def _class_fields(self) -> dict[str, dict[str, int]]: ...
        @_class_fields.setter
        def _class_fields(self, value: dict[str, dict[str, int]]) -> None: ...
        _loop_stack: list[object]

        def _loop_value_target_specs(
            self,
            targets: list[str],
            value_type: HirType | None,
            error_message: str,
        ) -> list[tuple[str, HirType, str]]: ...
        def _bind_loop_target(
            self, name: str, target_type: HirType
        ) -> tuple[MirVar | None, MirVar]: ...
        @override
        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...
        def _loop_info(self, merge_label: str, continue_label: str) -> object: ...
        def _restore_loop_target(self, name: str, old_binding: MirVar | None) -> None: ...
        def _store_loop_value_targets(
            self,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
            value: MirVar,
            value_type: HirType | None,
        ) -> None: ...
        def _lower_sequence_protocol_index_loop(
            self,
            stmt: HirFor,
            obj_var: MirVar,
            len_var: MirVar,
            getitem_method: HirFunction,
            target_specs: list[tuple[str, HirType, str]],
        ) -> None: ...
        def _emit_sequence_protocol_len(
            self, obj_var: MirVar, len_method: HirFunction
        ) -> MirVar: ...
        def _emit_sequence_protocol_getitem(
            self,
            obj_var: MirVar,
            idx_var: MirVar,
            getitem_method: HirFunction,
            value_type: HirType | None,
        ) -> MirVar: ...
        def _emit_sequence_protocol_getitem_addr(
            self,
            obj_var: MirVar,
            idx_var: MirVar,
            getitem_method: HirFunction,
        ) -> MirVar | None: ...
        def _sequence_protocol_item_type(self, getitem_method: HirFunction) -> HirType: ...
        @override
        def _emit_sequence_protocol_method_call(
            self,
            obj_var: MirVar,
            method: HirFunction,
            args: list[MirVar],
            result: MirVar,
        ) -> None: ...
        def _sequence_vref_call_uses_clean_abi(self, method: HirFunction) -> bool: ...
        def _mangle_method_name(self, method: HirFunction) -> str: ...
        def _emit_clean_vref_method_invoke(
            self,
            obj_var: MirVar,
            method: HirFunction,
            args: list[MirVar],
            result: MirVar,
        ) -> bool: ...
        @override
        def _call_may_unwind_for_function_cleanup(
            self, function: HirFunction | None
        ) -> bool: ...
        def _current_function_can_use_clean_dynamic_dispatch(self) -> bool: ...

else:

    class _SequenceLoopHost:
        """No-op runtime base class; substituted by the sequence contract during static type checking."""


class SequenceLoopLoweringMixin(CleanVrefInvokeMixin):
    """Lower sequence protocol loops using `__len__`/`__getitem__`."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # match property setter contract parameter name

    def _lower_for_sequence_protocol(
        self: _SequenceLoopHost,
        stmt: HirFor,
        iterable_type: HirType,
    ) -> None:
        del iterable_type
        len_method = stmt.loop_dispatch.sequence_len_function
        getitem_method = stmt.loop_dispatch.sequence_getitem_function
        if not isinstance(len_method, HirFunction) or not isinstance(
            getitem_method,
            HirFunction,
        ):
            raise TypeError("sequence protocol loop is missing resolved methods")
        receiver = stmt.loop_dispatch.cref_receiver or stmt.iterable
        obj_var, _ = self._lower_expr(receiver)
        len_var = self._emit_sequence_protocol_len(obj_var, len_method)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
        value_type = self._sequence_protocol_item_type(getitem_method)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
        self._lower_sequence_protocol_index_loop(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
            stmt,
            obj_var,
            len_var,
            getitem_method,
            self._loop_value_target_specs(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
                stmt.targets,
                value_type,
                "for over sequence protocol expects one target or tuple-arity targets",
            ),
        )

    def _lower_for_enumerate_sequence_protocol(
        self: _SequenceLoopHost,
        stmt: HirFor,
        iterable_type: HirType,
    ) -> None:
        del iterable_type
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(sequence protocol) expects two targets")
        if not isinstance(stmt.iterable, HirCall) or not stmt.iterable.args:
            raise TypeError("enumerate(sequence protocol) requires a call source")
        len_method = stmt.loop_dispatch.sequence_len_function
        getitem_method = stmt.loop_dispatch.sequence_getitem_function
        if not isinstance(len_method, HirFunction) or not isinstance(
            getitem_method,
            HirFunction,
        ):
            raise TypeError("sequence protocol loop is missing resolved methods")
        receiver = stmt.loop_dispatch.cref_receiver or stmt.iterable.args[0]
        obj_var, _ = self._lower_expr(receiver)
        len_var = self._emit_sequence_protocol_len(obj_var, len_method)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
        value_type = self._sequence_protocol_item_type(getitem_method)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_sequence_protocol_index_loop(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
            stmt,
            obj_var,
            len_var,
            getitem_method,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], value_type, "value"),
            ],
        )

    def _lower_sequence_protocol_index_loop(
        self: _SequenceLoopHost,
        stmt: HirFor,
        obj_var: MirVar,
        len_var: MirVar,
        getitem_method: HirFunction,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc

        idx_alloc = mf.new_var("seq_idx_addr")
        idx_alloc.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc)
        )
        zero = self._zero_value(mf, int64_type)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=idx_alloc),
            )
        )

        cond_block = mf.new_block("for_seq_cond")
        body_block = mf.new_block("for_seq_body")
        step_block = mf.new_block("for_seq_step")
        merge_block = mf.new_block("for_seq_merge")
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
        idx_val = mf.new_var("seq_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        cond_val = mf.new_var("seq_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=cond_val,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(kind="var", value=len_var),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_val),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
        for target_name, _, source in target_specs:
            if source == "index":
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=idx_val),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    )
                )
        value_type = self._sequence_protocol_item_type(getitem_method)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
        value_var = self._emit_sequence_protocol_getitem(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
            obj_var, idx_val, getitem_method, value_type
        )
        self._store_loop_value_targets(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
            target_specs, target_allocs, value_var, value_type
        )
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

        self._current_block = step_block  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
        step_idx = mf.new_var("seq_idx")
        step_idx.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=step_idx,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        one = mf.new_var("one")
        one.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
            MirInstr(
                opcode=Opcode.ADD,
                dest=one,
                lhs=MirOperand(kind="const", value=1, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            )
        )
        next_idx = mf.new_var("seq_next_idx")
        next_idx.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
            MirInstr(
                opcode=Opcode.ADD,
                dest=next_idx,
                lhs=MirOperand(kind="var", value=step_idx),
                rhs=MirOperand(kind="var", value=one),
            )
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=next_idx),
                rhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
        _ = self._loop_stack.pop()  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract

    def _emit_sequence_protocol_len(
        self: _SequenceLoopHost,
        obj_var: MirVar,
        len_method: HirFunction,
    ) -> MirVar:
        result = self._current_func.new_var("seq_len")  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
        result.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._emit_sequence_protocol_method_call(obj_var, len_method, [], result)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
        return result

    def _emit_sequence_protocol_getitem(
        self: _SequenceLoopHost,
        obj_var: MirVar,
        idx_var: MirVar,
        getitem_method: HirFunction,
        value_type: HirType | None,
    ) -> MirVar:
        raw_type = (
            self._canonical_type(getitem_method.return_type)
            if getitem_method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        result = self._current_func.new_var("seq_item")  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
        result.type = raw_type
        self._emit_sequence_protocol_method_call(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
            obj_var, getitem_method, [idx_var], result
        )
        if isinstance(raw_type, (HirRefType, HirCrefType)):
            inner_type = self._canonical_type(value_type or raw_type.inner)
            clean_ref = self._function_returns_clean_ref_callable_storage_value(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment propagates clean callable ABI via host contract
                getitem_method
            )
            if clean_ref:
                self._mark_ref_inner_clean_callable_storage_abi(result, raw_type)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment propagates clean callable ABI via host contract
                if isinstance(inner_type, HirFuncType):
                    result.ref_inner_callable_abi = "clean"
            if (
                isinstance(inner_type, HirUnresolvedType)
                and inner_type.name in self._class_fields  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering helpers via host contract
            ):
                result.type = inner_type
                result.type_hint = inner_type.name
                if clean_ref:
                    self._mark_clean_callable_storage_abi(result, inner_type)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment propagates clean callable ABI via host contract
                return result
            loaded = self._current_func.new_var("seq_item_load")  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
            loaded.type = value_type or raw_type.inner
            if clean_ref:
                self._mark_clean_callable_storage_abi(loaded, inner_type)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment propagates clean callable ABI via host contract
                if isinstance(inner_type, HirFuncType):
                    loaded.callable_abi = "clean"
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=loaded,
                    lhs=MirOperand(kind="var", value=result),
                )
            )
            return loaded
        if (
            self._function_returns_clean_callable_value(getitem_method)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment propagates clean callable ABI via host contract
            or self._function_returns_clean_callable_storage_value(getitem_method)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment propagates clean callable ABI via host contract
            or self._function_returns_clean_callable_list_value(getitem_method)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment propagates clean callable ABI via host contract
            or self._function_returns_clean_callable_dict_value(getitem_method)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment propagates clean callable ABI via host contract
            or self._function_returns_clean_callable_set_value(getitem_method)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment propagates clean callable ABI via host contract
        ):
            self._mark_clean_callable_storage_abi(result, raw_type)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment propagates clean callable ABI via host contract
            if isinstance(raw_type, HirFuncType):
                result.callable_abi = "clean"
        return result

    def _emit_sequence_protocol_getitem_addr(
        self: _SequenceLoopHost,
        obj_var: MirVar,
        idx_var: MirVar,
        getitem_method: HirFunction,
    ) -> MirVar | None:
        raw_type = (
            self._canonical_type(getitem_method.return_type)
            if getitem_method.return_type
            else None
        )
        if not isinstance(raw_type, (HirRefType, HirCrefType)):
            return None
        result = self._current_func.new_var("seq_item_ref")  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
        result.type = raw_type
        self._emit_sequence_protocol_method_call(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
            obj_var, getitem_method, [idx_var], result
        )
        if self._function_returns_clean_ref_callable_storage_value(getitem_method):  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment propagates clean callable ABI via host contract
            self._mark_ref_inner_clean_callable_storage_abi(result, raw_type)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment propagates clean callable ABI via host contract
            if isinstance(self._canonical_type(raw_type.inner), HirFuncType):
                result.ref_inner_callable_abi = "clean"
        return result

    def _sequence_protocol_item_type(
        self: _SequenceLoopHost, getitem_method: HirFunction
    ) -> HirType:
        raw_type = (
            self._canonical_type(getitem_method.return_type)
            if getitem_method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        if isinstance(raw_type, (HirRefType, HirCrefType)):
            item_type = self._canonical_type(raw_type.inner)
            if item_type is None:
                raise TypeError("sequence __getitem__ requires a resolved inner type")
            return item_type
        if raw_type is None:
            raise TypeError("sequence __getitem__ requires a resolved return type")
        return raw_type

    def _emit_sequence_protocol_method_call(
        self: _SequenceLoopHost,
        obj_var: MirVar,
        method: HirFunction,
        args: list[MirVar],
        result: MirVar,
    ) -> None:
        snapshot_host = cast(CallClassSnapshotHost, cast(object, self))
        obj_type = cast(HirType | None, obj_var.type)
        canonical_obj_type = self._canonical_type(obj_type)
        is_vref_receiver = isinstance(canonical_obj_type, HirVrefType)
        snapshotted_args: list[MirVar] = []
        for idx, arg_var in enumerate(args):
            param_index = idx + 1
            param_node = (
                method.params[param_index] if param_index < len(method.params) else None
            )
            expected_type = (
                param_node.type_annotation or param_node.resolved_type
                if param_node is not None
                else cast(HirType | None, arg_var.type)
            )
            canonical_expected = self._canonical_type(expected_type)
            canonical_actual = self._canonical_type(cast(HirType | None, arg_var.type))
            if (
                isinstance(canonical_expected, HirCrefType)
                and not isinstance(canonical_actual, (HirRefType, HirCrefType))
                and not arg_var.type_hint
            ):
                cref_slot = self._current_func.new_var("seq_cref_arg")  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
                cref_slot.type = canonical_expected.inner
                inner_canonical = self._canonical_type(canonical_expected.inner)
                if (
                    isinstance(inner_canonical, HirUnresolvedType)
                    and inner_canonical.name in self._class_fields  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment checks class fields via host contract
                ):
                    cref_slot.type_hint = inner_canonical.name
                if arg_var.callable_abi == "clean":
                    cref_slot.callable_abi = "clean"
                    cref_slot.ref_inner_callable_abi = "clean"
                self._copy_callable_storage_abi_preserving_existing(cref_slot, arg_var)  # pyright: ignore[reportPrivateUsage]  # preserve clean callable storage ABI across cref staging
                if arg_var.callable_storage_abi is not None:
                    cref_slot.ref_inner_callable_storage_abi = arg_var.callable_storage_abi
                entry = self._current_func.entry_block or self._current_block  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
                insert_at = 0
                while insert_at < len(entry.instructions):
                    inst = entry.instructions[insert_at]
                    if not isinstance(inst, MirInstr) or inst.opcode != Opcode.ALLOCA:
                        break
                    insert_at += 1
                entry.instructions.insert(
                    insert_at, MirInstr(opcode=Opcode.ALLOCA, dest=cref_slot)
                )
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=arg_var),
                        rhs=MirOperand(kind="var", value=cref_slot),
                    )
                )
                if (
                    isinstance(inner_canonical, HirUnresolvedType)
                    and self._class_has_cleanup_effect(inner_canonical.name)  # pyright: ignore[reportPrivateUsage]  # release owned rvalue staged for cref parameter
                ):
                    self._register_initialized_class_cleanup(  # pyright: ignore[reportPrivateUsage]  # release owned rvalue staged for cref parameter
                        cref_slot.name, inner_canonical.name
                    )
                arg_var = cref_slot
            snapped = snapshot_by_value_class_arg(
                snapshot_host,
                arg_var,
                expected_type,
                param=param_node,
                is_captured_param=False,
                is_lvalue_arg=False,
            )
            if is_vref_receiver and snapped is not arg_var:
                loaded = self._current_func.new_var("seq_class_arg")  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
                loaded.type = expected_type
                loaded.mark_cleanup_resource_owned("class")
                loaded.call_class_snapshot_guard = snapped.call_class_snapshot_guard
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
                    MirInstr(
                        opcode=Opcode.LOAD,
                        dest=loaded,
                        lhs=MirOperand(kind="var", value=snapped),
                    )
                )
                snapped = loaded
            snapshotted_args.append(snapped)
        args = snapshotted_args
        if isinstance(canonical_obj_type, HirVrefType):
            if self._sequence_vref_call_uses_clean_abi(method):  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
                release_call_class_arg_snapshots(snapshot_host, args)
                if self._emit_clean_vref_method_invoke(obj_var, method, args, result):  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
                    return
                meta = {
                    "method": method,
                    "args": args,
                    "target_type": canonical_obj_type.inner,
                    "vref_abi": "clean",
                }
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
                    MirInstr(
                        opcode=Opcode.VREF_CALL,
                        dest=result,
                        lhs=MirOperand(kind="var", value=obj_var),
                        rhs=MirOperand(kind="const", value=meta),
                    )
                )
                return
            name = method.source_name or method.name or "vref sequence method"
            raise TypeError(
                f"{name}: unsupported legacy vref sequence protocol call; use clean vref ABI"
            )
        lowered_args = [obj_var, *args]
        mangled = self._mangle_method_name(method)  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
        _ = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=result,
            return_type=cast(HirType | None, result.type),
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(method),  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
        )

    def _sequence_vref_call_uses_clean_abi(
        self: _SequenceLoopHost, _method: HirFunction
    ) -> bool:
        if not self._current_function_can_use_clean_dynamic_dispatch():  # pyright: ignore[reportPrivateUsage]  # sequence iterator fragment invokes shared lowering via host contract
            return False
        return self._uses_zero_cost_exceptions()

    def _mangle_method_name(self: _SequenceLoopHost, method: HirFunction) -> str:
        owner_cls_name = method.symbol_identity.owner_name
        if owner_cls_name is None and method.params:
            self_type = (
                method.params[0].type_annotation or method.params[0].resolved_type
            )
            if isinstance(self_type, HirUnresolvedType):
                owner_cls_name = self_type.name
        return self._function_abi_symbol_name(
            method,
            fallback_owner_name=owner_cls_name,
        )
