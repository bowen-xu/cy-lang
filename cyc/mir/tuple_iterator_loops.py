"""MIR lowering for saved tuple iterator objects."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.hir.nodes import (
    HirCall,
    HirExpression,
    HirFor,
    HirFuncType,
    HirPrimitiveType,
    HirRefType,
    HirTupleType,
    HirType,
    PrimitiveKind,
)
from cyc.hir.type_nodes import HirIteratorTypeMetadata
from cyc.mir.cleanup_contract import CleanupLoopInfo
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.callable_storage_abi import CallableStorageAbi
    from cyc.mir.lower_host import LoweringHost

__all__: list[str] = ["TupleIteratorLoweringMixin"]


if TYPE_CHECKING:

    class _TupleIteratorLoopHost(LoweringHost, Protocol):
        """Declare host capabilities consumed by the tuple iterator fragment."""

        _current_func: MirFunction
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        _loop_stack: list[CleanupLoopInfo]

        @override
        def _lower_expr(self, expression: HirExpression) -> tuple[MirVar, HirType | None]: ...
        def _tuple_iterator_value_type(self, typ: HirType) -> HirType: ...
        def _tuple_iterator_tuple_type(self, typ: HirType) -> HirTupleType: ...
        def _tuple_iterator_tuple_slot(
            self, iter_var: MirVar, iterator_type: HirType
        ) -> MirVar: ...
        def _tuple_iterator_index_slot(self, iter_var: MirVar) -> MirVar: ...
        def _tuple_iterator_target_callable_abi(
            self,
            iter_var: MirVar,
            tuple_type: HirTupleType,
            target_type: HirType | None,
        ) -> str | None: ...
        def _bind_loop_target(
            self, name: str, target_type: HirType
        ) -> tuple[MirVar | None, MirVar]: ...
        def _restore_loop_target(self, name: str, old_binding: MirVar | None) -> None: ...
        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...
        def _loop_info(self, merge_label: str, continue_label: str) -> CleanupLoopInfo: ...
        @override
        def _copy_callable_storage_abi(self, target: MirVar, source: MirVar | None) -> None: ...
        def _increment_int64_slot(self, slot: MirVar, name: str) -> None: ...
        def _load_int64(self, slot: MirVar, prefix: str) -> MirVar: ...
        def _tuple_child_callable_storage_abi(
            self, abi: CallableStorageAbi | None, index: int
        ) -> CallableStorageAbi | None: ...
        def _tuple_elem_addr(
            self, tuple_ptr: MirVar, elem_type: HirType, index: int, name: str
        ) -> MirVar: ...
        def _coerce_tuple_iter_value(
            self, value: MirVar, value_type: HirType, target_type: HirType | None
        ) -> MirVar: ...
        def _iterator_type_metadata(self, typ: HirType) -> HirIteratorTypeMetadata: ...
        @override
        def _enter_scope(self) -> None: ...
        @override
        def _leave_scope(self) -> None: ...
        @override
        def _lower_stmt(self, statement: object) -> None: ...
        def _lower_tuple_iterator_loop(
            self,
            stmt: HirFor,
            iterator_type: HirType,
            iter_var: MirVar,
            target_specs: list[tuple[str, HirType, str]],
        ) -> None: ...
        def _lower_tuple_iterator_cases(
            self,
            stmt: HirFor,
            tuple_type: HirTupleType,
            tuple_var: MirVar,
            idx_val: MirVar,
            idx_addr: MirVar,
            loop_index_alloc: MirVar | None,
            dispatch_blocks: list[MirBasicBlock],
            trap_block: MirBasicBlock,
            step_block: MirBasicBlock,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
        ) -> None: ...
        def _lower_tuple_iterator_body(
            self,
            stmt: HirFor,
            tuple_type: HirTupleType,
            tuple_var: MirVar,
            index: int,
            elem_type: HirType,
            idx_addr: MirVar,
            loop_index_alloc: MirVar | None,
            step_block: MirBasicBlock,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
        ) -> None: ...

else:

    class _TupleIteratorLoopHost:
        """Empty runtime base class; replaced by the loop contract during static checking."""


class TupleIteratorLoweringMixin:
    """Lower loops over `iter(tuple[...])` state objects."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Keep parameter name compatible with property setter contract

    def _lower_for_tuple_iterator(
        self: _TupleIteratorLoopHost, stmt: HirFor, iterator_type: HirType
    ) -> None:
        if len(stmt.targets) != 1:
            raise TypeError("for over tuple iterator expects one target")
        iter_var, _ = self._lower_expr(stmt.iterable)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        self._lower_tuple_iterator_loop(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            stmt,
            iterator_type,
            iter_var,
            [
                (
                    stmt.targets[0],
                    self._tuple_iterator_value_type(iterator_type),  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                    "value",
                )
            ],
        )

    def _lower_for_enumerate_tuple_iterator(
        self: _TupleIteratorLoopHost, stmt: HirFor, iterator_type: HirType
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(tuple iterator) expects two targets")
        if not isinstance(stmt.iterable, HirCall) or not stmt.iterable.args:
            raise TypeError("enumerate(tuple iterator) requires a call source")
        iter_var, _ = self._lower_expr(stmt.iterable.args[0])  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_tuple_iterator_loop(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            stmt,
            iterator_type,
            iter_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (
                    stmt.targets[1],
                    self._tuple_iterator_value_type(iterator_type),  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                    "value",
                ),
            ],
        )

    def _lower_tuple_iterator_loop(
        self: _TupleIteratorLoopHost,
        stmt: HirFor,
        iterator_type: HirType,
        iter_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        tuple_type = self._tuple_iterator_tuple_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        if not tuple_type.elements:
            return

        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            if (
                self._tuple_iterator_target_callable_abi(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                    iter_var, tuple_type, target_type
                )
                == "clean"
            ):
                alloc.callable_abi = "clean"
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc

        loop_index_alloc = None
        if any(source == "index" for _, _, source in target_specs):
            loop_index_alloc = mf.new_var("tuple_iter_enum_idx_addr")
            loop_index_alloc.type = int64_type
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                MirInstr(opcode=Opcode.ALLOCA, dest=loop_index_alloc)
            )
            zero = self._zero_value(mf, int64_type)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=zero),
                    rhs=MirOperand(kind="var", value=loop_index_alloc),
                )
            )

        cond_block = mf.new_block("for_tuple_iter_cond")
        merge_block = mf.new_block("for_tuple_iter_merge")
        dispatch_blocks = [
            mf.new_block(f"for_tuple_iter_case{idx}")
            for idx, _ in enumerate(tuple_type.elements)
        ]
        trap_block = mf.new_block("for_tuple_iter_oob")
        step_block = mf.new_block("for_tuple_iter_step")
        loop_info = self._loop_info(merge_block.label, step_block.label)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        self._loop_stack.append(loop_info)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract

        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        tuple_slot = self._tuple_iterator_tuple_slot(iter_var, iterator_type)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        tuple_var = mf.new_var("tuple_iter_tuple")
        tuple_var.type = tuple_type
        self._copy_callable_storage_abi(tuple_var, iter_var)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=tuple_var,
                lhs=MirOperand(kind="var", value=tuple_slot),
            )
        )
        idx_addr = self._tuple_iterator_index_slot(iter_var)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        idx_val = mf.new_var("tuple_iter_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_addr),
            )
        )

        cond_val = mf.new_var("tuple_iter_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=cond_val,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(
                    kind="const", value=len(tuple_type.elements), type=int64_type
                ),
            )
        )
        done_block = mf.new_block("for_tuple_iter_done")
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_val),
            rhs=MirOperand(
                kind="const", value=(dispatch_blocks[0].label, done_block.label)
            ),
        )

        self._current_block = done_block  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=merge_block.label),
        )

        self._lower_tuple_iterator_cases(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            stmt,
            tuple_type,
            tuple_var,
            idx_val,
            idx_addr,
            loop_index_alloc,
            dispatch_blocks,
            trap_block,
            step_block,
            target_specs,
            target_allocs,
        )

        self._current_block = step_block  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        if loop_index_alloc is not None:
            self._increment_int64_slot(loop_index_alloc, "tuple_iter_enum_idx")  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = trap_block  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract

        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        _ = self._loop_stack.pop()  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract

    def _lower_tuple_iterator_cases(
        self: _TupleIteratorLoopHost,
        stmt: HirFor,
        tuple_type: HirTupleType,
        tuple_var: MirVar,
        idx_val: MirVar,
        idx_addr: MirVar,
        loop_index_alloc: MirVar | None,
        dispatch_blocks: list[MirBasicBlock],
        trap_block: MirBasicBlock,
        step_block: MirBasicBlock,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
    ) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        for idx, elem_type in enumerate(tuple_type.elements):
            self._current_block = dispatch_blocks[idx]  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            next_dispatch = (
                dispatch_blocks[idx + 1]
                if idx + 1 < len(dispatch_blocks)
                else trap_block
            )
            is_match = self._current_func.new_var("tuple_iter_is_index")  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            case_body = self._current_func.new_block(f"for_tuple_iter_body{idx}")  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                MirInstr(
                    opcode=Opcode.CMP_EQ,
                    dest=is_match,
                    lhs=MirOperand(kind="var", value=idx_val),
                    rhs=MirOperand(kind="const", value=idx, type=int64_type),
                )
            )
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(
                    kind="const", value=(case_body.label, next_dispatch.label)
                ),
            )

            self._current_block = case_body  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            self._lower_tuple_iterator_body(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                stmt,
                tuple_type,
                tuple_var,
                idx,
                elem_type,
                idx_addr,
                loop_index_alloc,
                step_block,
                target_specs,
                target_allocs,
            )

    def _lower_tuple_iterator_body(
        self: _TupleIteratorLoopHost,
        stmt: HirFor,
        _tuple_type: HirTupleType,
        tuple_var: MirVar,
        index: int,
        elem_type: HirType,
        idx_addr: MirVar,
        loop_index_alloc: MirVar | None,
        step_block: MirBasicBlock,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
    ) -> None:
        if loop_index_alloc is not None:
            enum_idx = self._load_int64(loop_index_alloc, "tuple_iter_enum_idx")  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            for target_name, _, source in target_specs:
                if source == "index":
                    self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                        MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind="var", value=enum_idx),
                            rhs=MirOperand(
                                kind="var", value=target_allocs[target_name]
                            ),
                        )
                    )

        elem_addr = self._tuple_elem_addr(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            tuple_var, elem_type, index, "tuple_iter_elem"
        )
        elem_val = self._current_func.new_var("tuple_iter_value")  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        elem_val.type = elem_type
        self._copy_callable_storage_abi(elem_val, elem_addr)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=elem_val,
                lhs=MirOperand(kind="var", value=elem_addr),
            )
        )
        self._increment_int64_slot(idx_addr, "tuple_iter_idx")  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        for target_name, _, source in target_specs:
            if source == "value":
                value_to_store = self._coerce_tuple_iter_value(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                    elem_val,
                    elem_type,
                    cast(HirType | None, target_allocs[target_name].type),
                )
                if value_to_store is elem_val:
                    self._copy_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                        target_allocs[target_name], elem_val
                    )
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=value_to_store),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    )
                )

        self._enter_scope()  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        for s in stmt.body:
            self._lower_stmt(s)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        self._leave_scope()  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        if self._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

    def _tuple_iterator_tuple_slot(
        self: _TupleIteratorLoopHost, iter_var: MirVar, iterator_type: HirType
    ) -> MirVar:
        slot = self._current_func.new_var("tuple_iter_tuple_slot")  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        slot.type = HirRefType(inner=self._tuple_iterator_tuple_type(iterator_type))  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        self._copy_callable_storage_abi(slot, iter_var)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return slot

    def _tuple_iterator_index_slot(
        self: _TupleIteratorLoopHost, iter_var: MirVar
    ) -> MirVar:
        slot = self._current_func.new_var("tuple_iter_index_slot")  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=1),
            )
        )
        return slot

    def _tuple_iterator_storage_type(
        self: _TupleIteratorLoopHost, iterator_type: HirType
    ) -> HirType:
        from cyc.hir.nodes import HirUnresolvedType

        storage_type = HirUnresolvedType(name="tuple.iterator.storage")
        storage_type.iterator_metadata.elements = self._iterator_type_metadata(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            iterator_type
        ).elements
        storage_type.iterator_metadata.value_type = self._tuple_iterator_value_type(  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared lowering via host contract
            iterator_type
        )
        return storage_type

    def _tuple_iterator_target_callable_abi(
        self: _TupleIteratorLoopHost,
        iter_var: MirVar,
        tuple_type: HirTupleType,
        target_type: HirType | None,
    ) -> str | None:
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return None
        storage_abi = iter_var.callable_storage_abi
        if storage_abi is None or storage_abi.kind != "tuple":
            return None
        if not tuple_type.elements:
            return None
        for index in range(len(tuple_type.elements)):
            child = self._tuple_child_callable_storage_abi(storage_abi, index)  # pyright: ignore[reportPrivateUsage]  # tuple iterator fragment calls shared helper via host contract
            if child is None or child.kind != "callable":
                return None
        return "clean"
