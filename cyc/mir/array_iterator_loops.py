"""MIR lowering for saved array iterator objects."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, override

from cyc.hir.nodes import (
    HirCall,
    HirExpression,
    HirFor,
    HirPrimitiveType,
    HirRefType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupLoopInfo
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.lower_host import LoweringHost

__all__: list[str] = ["ArrayIteratorLoopLoweringMixin"]


if TYPE_CHECKING:

    class _ArrayIteratorLoopHost(LoweringHost, Protocol):
        """Declare host capabilities consumed by the array iterator fragment."""

        _current_func: MirFunction
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        _loop_stack: list[CleanupLoopInfo]

        @override
        def _lower_expr(self, expression: HirExpression) -> tuple[MirVar, HirType | None]: ...
        def _array_iterator_value_type(self, typ: HirType) -> HirType: ...
        def _loop_value_target_specs(
            self,
            targets: list[str],
            value_type: HirType,
            error_message: str,
        ) -> list[tuple[str, HirType, str]]: ...
        def _bind_loop_target(
            self, name: str, target_type: HirType
        ) -> tuple[MirVar | None, MirVar]: ...
        def _restore_loop_target(self, name: str, old_binding: MirVar | None) -> None: ...
        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...
        def _loop_info(self, merge_label: str, continue_label: str) -> CleanupLoopInfo: ...
        def _array_iterator_array_type(self, typ: HirType) -> HirType: ...
        def _array_iterator_size(self, typ: HirType) -> int: ...
        @override
        def _copy_callable_storage_abi(self, target: MirVar, source: MirVar | None) -> None: ...
        def _load_int64(self, slot: MirVar, prefix: str) -> MirVar: ...
        def _increment_int64_slot(self, slot: MirVar, name: str) -> None: ...
        def _apply_array_element_callable_storage_metadata(
            self,
            target: MirVar,
            target_type: HirType | None,
            array_var: MirVar | None,
            array_callable_storage_abi: CallableStorageAbi | None = None,
        ) -> CallableStorageAbi | None: ...
        def _store_loop_value_targets(
            self,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
            value: MirVar,
            value_type: HirType,
        ) -> None: ...
        @override
        def _enter_scope(self) -> None: ...
        @override
        def _leave_scope(self) -> None: ...
        @override
        def _lower_stmt(self, statement: object) -> None: ...
        def _lower_array_iterator_loop(
            self,
            stmt: HirFor,
            iterator_type: HirType,
            iter_var: MirVar,
            target_specs: list[tuple[str, HirType, str]],
        ) -> None: ...
        def _array_iterator_array_slot(
            self, iter_var: MirVar, iterator_type: HirType
        ) -> MirVar: ...
        def _array_iterator_index_slot(self, iter_var: MirVar) -> MirVar: ...

else:

    class _ArrayIteratorLoopHost:
        """Empty runtime base class; replaced by the loop contract during static checking."""


class ArrayIteratorLoopLoweringMixin:
    """Lower loops over `iter(array[T, N])` state objects."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Keep property setter contract parameter name

    def _lower_for_array_iterator(
        self: _ArrayIteratorLoopHost,
        stmt: HirFor,
        iterator_type: HirType,
    ) -> None:
        iter_var, _ = self._lower_expr(stmt.iterable)  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        value_type = self._array_iterator_value_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        self._lower_array_iterator_loop(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            stmt,
            iterator_type,
            iter_var,
            self._loop_value_target_specs(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
                stmt.targets,
                value_type,
                "for over array iterator expects one target or tuple-arity targets",
            ),
        )

    def _lower_for_enumerate_array_iterator(
        self: _ArrayIteratorLoopHost,
        stmt: HirFor,
        iterator_type: HirType,
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(array iterator) expects two targets")
        if not isinstance(stmt.iterable, HirCall) or not stmt.iterable.args:
            raise TypeError("enumerate(array iterator) requires a call source")
        iter_var, _ = self._lower_expr(stmt.iterable.args[0])  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_array_iterator_loop(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            stmt,
            iterator_type,
            iter_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (
                    stmt.targets[1],
                    self._array_iterator_value_type(iterator_type),  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
                    "value",
                ),
            ],
        )

    def _lower_array_iterator_loop(
        self: _ArrayIteratorLoopHost,
        stmt: HirFor,
        iterator_type: HirType,
        iter_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        elem_type = self._array_iterator_value_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
                target_name, target_type
            )
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc

        enum_index_alloc = None
        if any(source == "index" for _, _, source in target_specs):
            enum_index_alloc = mf.new_var("array_iter_enum_idx_addr")
            enum_index_alloc.type = int64_type
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
                MirInstr(opcode=Opcode.ALLOCA, dest=enum_index_alloc)
            )
            zero = self._zero_value(mf, int64_type)  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=zero),
                    rhs=MirOperand(kind="var", value=enum_index_alloc),
                )
            )

        cond_block = mf.new_block("for_array_iter_cond")
        body_block = mf.new_block("for_array_iter_body")
        step_block = mf.new_block("for_array_iter_step")
        merge_block = mf.new_block("for_array_iter_merge")
        self._loop_stack.append(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            self._loop_info(merge_block.label, step_block.label)  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        )

        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        array_addr = self._array_iterator_array_slot(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            iter_var, iterator_type
        )
        array_var = mf.new_var("array_iter_array")
        array_var.type = self._array_iterator_array_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        self._copy_callable_storage_abi(array_var, array_addr)  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=array_var,
                lhs=MirOperand(kind="var", value=array_addr),
            )
        )
        idx_addr = self._array_iterator_index_slot(iter_var)  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        idx_val = mf.new_var("array_iter_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_addr),
            )
        )
        cond_val = mf.new_var("array_iter_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=cond_val,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(
                    kind="const",
                    value=self._array_iterator_size(iterator_type),  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
                    type=int64_type,
                ),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_val),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        if enum_index_alloc is not None:
            enum_idx = self._load_int64(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
                enum_index_alloc, "array_iter_enum_idx"
            )
            for target_name, _, source in target_specs:
                if source == "index":
                    self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
                        MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind="var", value=enum_idx),
                            rhs=MirOperand(
                                kind="var", value=target_allocs[target_name]
                            ),
                        )
                    )

        elem_addr = mf.new_var("array_iter_elem")
        elem_addr.type = elem_type
        _ = self._apply_array_element_callable_storage_metadata(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            elem_addr,
            elem_type,
            array_var,
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=elem_addr,
                lhs=MirOperand(kind="var", value=array_var),
                rhs=MirOperand(kind="var", value=idx_val),
            )
        )
        elem_val = mf.new_var("array_iter_value")
        elem_val.type = elem_type
        _ = self._apply_array_element_callable_storage_metadata(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            elem_val,
            elem_type,
            array_var,
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=elem_val,
                lhs=MirOperand(kind="var", value=elem_addr),
            )
        )
        self._increment_int64_slot(idx_addr, "array_iter_idx")  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        self._store_loop_value_targets(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            target_specs, target_allocs, elem_val, elem_type
        )

        self._enter_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        for child in stmt.body:
            self._lower_stmt(child)  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        self._leave_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        if self._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

        self._current_block = step_block  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        if enum_index_alloc is not None:
            self._increment_int64_slot(enum_index_alloc, "array_iter_enum_idx")  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        _ = self._loop_stack.pop()  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
                target_name, old_binding
            )

    def _array_iterator_array_slot(
        self: _ArrayIteratorLoopHost, iter_var: MirVar, iterator_type: HirType
    ) -> MirVar:
        slot = self._current_func.new_var("array_iter_array_slot")  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        slot.type = HirRefType(inner=self._array_iterator_array_type(iterator_type))  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        self._copy_callable_storage_abi(slot, iter_var)  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return slot

    def _array_iterator_index_slot(
        self: _ArrayIteratorLoopHost, iter_var: MirVar
    ) -> MirVar:
        slot = self._current_func.new_var("array_iter_index_slot")  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow array-iterator host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=1),
            )
        )
        return slot
