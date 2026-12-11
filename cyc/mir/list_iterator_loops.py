"""MIR lowering for saved list iterator objects."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.hir.nodes import (
    HirCall,
    HirDictType,
    HirExpression,
    HirFor,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupLoopInfo
from cyc.mir.expression_helper_contract import (
    CallableStorageMetadata,
    NestedCallableAbis,
    OptionalCallableAbis,
)
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.lower_host import LoweringHost

__all__: list[str] = ["ListIteratorLoopLoweringMixin"]


if TYPE_CHECKING:

    class _ListIteratorLoopHost(LoweringHost, Protocol):
        """Declare loop and callable capabilities consumed by the list iterator fragment."""

        _current_func: MirFunction
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        _loop_stack: list[CleanupLoopInfo]

        @override
        def _lower_expr(self, expression: HirExpression) -> tuple[MirVar, HirType | None]: ...
        def _list_iterator_value_type(self, typ: HirType) -> HirType: ...
        def _loop_value_target_specs(
            self,
            targets: list[str],
            value_type: HirType,
            error_message: str,
        ) -> list[tuple[str, HirType, str]]: ...
        def _list_element_callable_storage_abi(
            self,
            list_var: MirVar | None,
            list_callable_storage_abi: CallableStorageAbi | None = None,
        ) -> CallableStorageAbi | None: ...
        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...
        def _loop_info(self, merge_label: str, continue_label: str) -> CleanupLoopInfo: ...
        def _bind_loop_target(
            self, name: str, target_type: HirType
        ) -> tuple[MirVar | None, MirVar]: ...
        def _restore_loop_target(self, name: str, old_binding: MirVar | None) -> None: ...
        def _increment_int64_slot(self, slot: MirVar, name: str) -> None: ...
        def _load_int64(self, slot: MirVar, prefix: str) -> MirVar: ...
        @override
        def _copy_callable_storage_abi(self, target: MirVar, source: MirVar | None) -> None: ...
        def _apply_list_element_callable_metadata(
            self, target: MirVar, element_type: HirType | None, **metadata: object
        ) -> None: ...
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
        def _lower_list_iterator_loop(
            self,
            stmt: HirFor,
            iterator_type: HirType,
            iter_var: MirVar,
            target_specs: list[tuple[str, HirType, str]],
        ) -> None: ...
        def _prepare_list_iterator_targets(
            self,
            *,
            target_specs: list[tuple[str, HirType, str]],
            elem_metadata: CallableStorageMetadata,
        ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]: ...
        def _build_list_iterator_condition(
            self,
            *,
            iterator_type: HirType,
            iter_var: MirVar,
            mf: MirFunction,
            int64_type: HirType,
            body_block: MirBasicBlock,
            merge_block: MirBasicBlock,
        ) -> tuple[MirVar, MirVar, MirVar]: ...
        def _lower_list_iterator_body(
            self,
            *,
            stmt: HirFor,
            mf: MirFunction,
            elem_type: HirType,
            list_var: MirVar,
            idx_addr: MirVar,
            idx_val: MirVar,
            loop_index_alloc: MirVar | None,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
            list_callable_storage_abi: CallableStorageAbi | None,
            elem_callable_storage_abi: CallableStorageAbi | None,
            elem_metadata: CallableStorageMetadata,
        ) -> None: ...
        def _list_iterator_list_slot(self, iter_var: MirVar, iterator_type: HirType) -> MirVar: ...
        def _list_iterator_index_slot(self, iter_var: MirVar, iterator_type: HirType) -> MirVar: ...
        def _list_iterator_owned_slot(self, iter_var: MirVar, iterator_type: HirType) -> MirVar: ...
        def _list_iterator_list_type(self, iterator_type: HirType) -> HirType: ...

else:

    class _ListIteratorLoopHost:
        """Empty runtime base class; substituted by the loop contract during static checking."""


class ListIteratorLoopLoweringMixin:
    """Lower loops over `iter(list[T])` state objects."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Parameter name matches property setter contract

    def _lower_for_list_iterator(
        self: _ListIteratorLoopHost, stmt: HirFor, iterator_type: HirType
    ) -> None:
        iter_var, _ = self._lower_expr(stmt.iterable)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering helpers via host contract
        value_type = self._list_iterator_value_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering helpers via host contract
        self._lower_list_iterator_loop(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering helpers via host contract
            stmt,
            iterator_type,
            iter_var,
            self._loop_value_target_specs(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
                stmt.targets,
                value_type,
                "for over list iterator expects one target or tuple-arity targets",
            ),
        )

    def _lower_for_enumerate_list_iterator(
        self: _ListIteratorLoopHost, stmt: HirFor, iterator_type: HirType
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(list iterator) expects two targets")
        if not isinstance(stmt.iterable, HirCall) or not stmt.iterable.args:
            raise TypeError("enumerate(list iterator) requires a call source")
        iter_var, _ = self._lower_expr(stmt.iterable.args[0])  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_list_iterator_loop(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            stmt,
            iterator_type,
            iter_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (
                    stmt.targets[1],
                    self._list_iterator_value_type(iterator_type),  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
                    "value",
                ),
            ],
        )

    def _lower_list_iterator_loop(
        self: _ListIteratorLoopHost,
        stmt: HirFor,
        iterator_type: HirType,
        iter_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        owns_temp_iter = (
            iter_var.owns_cleanup_resource("iterator")
            and not iter_var.cleanup_ownership_was_moved("iterator")
        )
        temp_slot: MirVar | None = None
        if owns_temp_iter:
            temp_slot = mf.new_var("temp_list_iter_slot")
            temp_slot.type = iterator_type
            self._copy_callable_storage_abi(temp_slot, iter_var)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            entry = mf.entry_block or self._current_block  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            entry.instructions.insert(0, MirInstr(opcode=Opcode.ALLOCA, dest=temp_slot))
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=iter_var),
                    rhs=MirOperand(kind="var", value=temp_slot),
                )
            )
            self._register_owned_iterator(temp_slot.name, iterator_type)
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        elem_type = self._list_iterator_value_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract

        list_callable_storage_abi = iter_var.callable_storage_abi
        elem_callable_storage_abi = self._list_element_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            iter_var, list_callable_storage_abi
        )
        elem_metadata = cast(
            CallableStorageMetadata,
            cast(
                object,
                self._project_list_element_callable_metadata(
                    iter_var, list_callable_storage_abi
                ),
            ),
        )
        old_bindings, target_allocs = self._prepare_list_iterator_targets(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            target_specs=target_specs,
            elem_metadata=elem_metadata,
        )
        loop_index_alloc = None
        if any(source == "index" for _, _, source in target_specs):
            loop_index_alloc = mf.new_var("list_iter_enum_idx_addr")
            loop_index_alloc.type = int64_type
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
                MirInstr(opcode=Opcode.ALLOCA, dest=loop_index_alloc)
            )
            zero = self._zero_value(mf, int64_type)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=zero),
                    rhs=MirOperand(kind="var", value=loop_index_alloc),
                )
            )

        cond_block = mf.new_block("for_list_iter_cond")
        body_block = mf.new_block("for_list_iter_body")
        step_block = mf.new_block("for_list_iter_step")
        merge_block = mf.new_block("for_list_iter_merge")
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract

        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        list_var, idx_addr, idx_val = self._build_list_iterator_condition(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            iterator_type=iterator_type,
            iter_var=iter_var,
            mf=mf,
            int64_type=int64_type,
            body_block=body_block,
            merge_block=merge_block,
        )

        self._current_block = body_block  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        self._lower_list_iterator_body(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            stmt=stmt,
            mf=mf,
            elem_type=elem_type,
            list_var=list_var,
            idx_addr=idx_addr,
            idx_val=idx_val,
            loop_index_alloc=loop_index_alloc,
            target_specs=target_specs,
            target_allocs=target_allocs,
            list_callable_storage_abi=list_callable_storage_abi,
            elem_callable_storage_abi=elem_callable_storage_abi,
            elem_metadata=elem_metadata,
        )
        if self._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

        self._current_block = step_block  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        if loop_index_alloc is not None:
            self._increment_int64_slot(loop_index_alloc, "list_iter_enum_idx")  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        _ = self._loop_stack.pop()  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        if temp_slot is not None:
            self._emit_single_temp_cleanup(temp_slot.name)

    def _build_list_iterator_condition(
        self: _ListIteratorLoopHost,
        *,
        iterator_type: HirType,
        iter_var: MirVar,
        mf: MirFunction,
        int64_type: HirType,
        body_block: MirBasicBlock,
        merge_block: MirBasicBlock,
    ) -> tuple[MirVar, MirVar, MirVar]:
        list_addr = self._list_iterator_list_slot(iter_var, iterator_type)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        list_var = mf.new_var("list_iter_list")
        list_var.type = self._list_iterator_list_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        self._copy_callable_storage_abi(list_var, iter_var)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=list_var,
                lhs=MirOperand(kind="var", value=list_addr),
            )
        )
        idx_addr = self._list_iterator_index_slot(iter_var, iterator_type)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
        idx_val = mf.new_var("list_iter_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_addr),
            )
        )
        len_var = mf.new_var("list_iter_len")
        len_var.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.LIST_LEN,
                dest=len_var,
                lhs=MirOperand(kind="var", value=list_var),
            )
        )
        cond_val = mf.new_var("list_iter_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=cond_val,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(kind="var", value=len_var),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_val),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )
        return list_var, idx_addr, idx_val

    def _prepare_list_iterator_targets(
        self: _ListIteratorLoopHost,
        *,
        target_specs: list[tuple[str, HirType, str]],
        elem_metadata: CallableStorageMetadata,
    ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]:
        """Bind list-iterator targets and propagate element callable metadata."""

        metadata = cast(dict[str, object], cast(object, elem_metadata))
        elem_callable_abi = cast(str | None, metadata["elem_callable_abi"])
        elem_list_elem_callable_abi = cast(
            str | None, metadata["elem_list_elem_callable_abi"]
        )
        elem_tuple_elem_callable_abis = cast(
            OptionalCallableAbis | None, metadata["elem_tuple_elem_callable_abis"]
        )
        elem_dict_value_callable_abi = cast(
            str | None, metadata["elem_dict_value_callable_abi"]
        )
        elem_dict_value_list_elem_callable_abi = cast(
            str | None, metadata["elem_dict_value_list_elem_callable_abi"]
        )
        elem_dict_value_tuple_elem_callable_abis = cast(
            OptionalCallableAbis | None,
            metadata["elem_dict_value_tuple_elem_callable_abis"],
        )
        elem_ref_inner_callable_abi = cast(
            str | None, metadata["elem_ref_inner_callable_abi"]
        )
        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, source in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
            if (
                source == "value"
                and elem_callable_abi == "clean"
                and isinstance(self._canonical_type(target_type), HirFuncType)
            ):
                alloc.callable_abi = "clean"
            if (
                source == "value"
                and elem_list_elem_callable_abi == "clean"
                and isinstance(self._canonical_type(target_type), HirListType)
            ):
                self._apply_list_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
                    alloc,
                    target_type,
                    elem_list_elem_callable_abi="clean",
                )
            if source == "value" and elem_ref_inner_callable_abi is not None:
                self._apply_list_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering via host contract
                    alloc,
                    target_type,
                    elem_ref_inner_callable_abi=elem_ref_inner_callable_abi,
                )
            if (
                source == "value"
                and elem_tuple_elem_callable_abis is not None
                and isinstance(self._canonical_type(target_type), HirTupleType)
            ):
                alloc.tuple_elem_callable_abis = elem_tuple_elem_callable_abis
            if source == "value" and isinstance(
                self._canonical_type(target_type), HirDictType
            ):
                alloc.dict_value_callable_abi = elem_dict_value_callable_abi
                alloc.dict_value_list_elem_callable_abi = (
                    elem_dict_value_list_elem_callable_abi
                )
                alloc.dict_value_tuple_elem_callable_abis = (
                    elem_dict_value_tuple_elem_callable_abis
                )
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        return old_bindings, target_allocs

    def _lower_list_iterator_body(
        self: _ListIteratorLoopHost,
        *,
        stmt: HirFor,
        mf: MirFunction,
        elem_type: HirType,
        list_var: MirVar,
        idx_addr: MirVar,
        idx_val: MirVar,
        loop_index_alloc: MirVar | None,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
        list_callable_storage_abi: CallableStorageAbi | None,
        elem_callable_storage_abi: CallableStorageAbi | None,
        elem_metadata: CallableStorageMetadata,
    ) -> None:
        metadata = cast(dict[str, object], cast(object, elem_metadata))
        elem_callable_abi = cast(str | None, metadata["elem_callable_abi"])
        elem_list_elem_callable_abi = cast(
            str | None, metadata["elem_list_elem_callable_abi"]
        )
        elem_tuple_elem_callable_abis = cast(
            OptionalCallableAbis | None, metadata["elem_tuple_elem_callable_abis"]
        )
        tuple_list_abis = cast(
            OptionalCallableAbis | None,
            metadata["elem_tuple_elem_list_elem_callable_abis"],
        )
        tuple_tuple_abis = cast(
            NestedCallableAbis | None,
            metadata["elem_tuple_elem_tuple_elem_callable_abis"],
        )
        tuple_dict_abis = cast(
            OptionalCallableAbis | None,
            metadata["elem_tuple_elem_dict_value_callable_abis"],
        )
        dict_list_abi = cast(
            str | None, metadata["elem_dict_value_list_elem_callable_abi"]
        )
        dict_tuple_abis = cast(
            OptionalCallableAbis | None,
            metadata["elem_dict_value_tuple_elem_callable_abis"],
        )
        dict_tuple_list_abis = cast(
            OptionalCallableAbis | None,
            metadata["elem_dict_value_tuple_elem_list_elem_callable_abis"],
        )
        dict_tuple_tuple_abis = cast(
            NestedCallableAbis | None,
            metadata["elem_dict_value_tuple_elem_tuple_elem_callable_abis"],
        )
        dict_tuple_dict_abis = cast(
            OptionalCallableAbis | None,
            metadata["elem_dict_value_tuple_elem_dict_value_callable_abis"],
        )
        elem_dict_value_callable_abi = cast(
            str | None, metadata["elem_dict_value_callable_abi"]
        )
        elem_ref_inner_callable_abi = cast(
            str | None, metadata["elem_ref_inner_callable_abi"]
        )
        if loop_index_alloc is not None:
            enum_idx = self._load_int64(loop_index_alloc, "list_iter_enum_idx")  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
            for target_name, _, source in target_specs:
                if source == "index":
                    self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
                        MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind="var", value=enum_idx),
                            rhs=MirOperand(
                                kind="var", value=target_allocs[target_name]
                            ),
                        )
                    )

        def apply_metadata(target: MirVar) -> None:
            self._apply_list_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
                target,
                elem_type,
                elem_callable_abi=elem_callable_abi,
                elem_list_elem_callable_abi=elem_list_elem_callable_abi,
                elem_tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                elem_tuple_elem_list_elem_callable_abis=tuple_list_abis,
                elem_tuple_elem_tuple_elem_callable_abis=tuple_tuple_abis,
                elem_tuple_elem_dict_value_callable_abis=tuple_dict_abis,
                elem_dict_value_callable_abi=elem_dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=dict_list_abi,
                elem_dict_value_tuple_elem_callable_abis=dict_tuple_abis,
                elem_dict_value_tuple_elem_list_elem_callable_abis=dict_tuple_list_abis,
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=dict_tuple_tuple_abis,
                elem_dict_value_tuple_elem_dict_value_callable_abis=dict_tuple_dict_abis,
                elem_ref_inner_callable_abi=elem_ref_inner_callable_abi,
            )

        elem_addr = mf.new_var("list_iter_elem")
        elem_addr.type = elem_type
        elem_addr.callable_storage_abi = elem_callable_storage_abi
        apply_metadata(elem_addr)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
            MirInstr(
                opcode=Opcode.LIST_GET_ADDR,
                dest=elem_addr,
                lhs=MirOperand(kind="var", value=list_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "elem_type": elem_type,
                        "index": idx_val,
                        "callable_storage_abi": list_callable_storage_abi,
                        "elem_callable_abi": elem_callable_abi,
                        "elem_list_elem_callable_abi": elem_list_elem_callable_abi,
                        "elem_tuple_elem_callable_abis": elem_tuple_elem_callable_abis,
                        "elem_tuple_elem_list_elem_callable_abis": tuple_list_abis,
                        "elem_tuple_elem_tuple_elem_callable_abis": tuple_tuple_abis,
                        "elem_tuple_elem_dict_value_callable_abis": tuple_dict_abis,
                        "elem_dict_value_callable_abi": elem_dict_value_callable_abi,
                        "elem_dict_value_list_elem_callable_abi": dict_list_abi,
                        "elem_dict_value_tuple_elem_callable_abis": dict_tuple_abis,
                        "elem_dict_value_tuple_elem_list_elem_callable_abis": dict_tuple_list_abis,
                        "elem_dict_value_tuple_elem_tuple_elem_callable_abis": (
                            dict_tuple_tuple_abis
                        ),
                        "elem_dict_value_tuple_elem_dict_value_callable_abis": dict_tuple_dict_abis,
                        "elem_ref_inner_callable_abi": elem_ref_inner_callable_abi,
                    },
                ),
            )
        )
        elem_val = mf.new_var("list_iter_value")
        elem_val.type = elem_type
        elem_val.callable_storage_abi = elem_callable_storage_abi
        apply_metadata(elem_val)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=elem_val,
                lhs=MirOperand(kind="var", value=elem_addr),
            )
        )
        self._increment_int64_slot(idx_addr, "list_iter_idx")  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
        self._store_loop_value_targets(target_specs, target_allocs, elem_val, elem_type)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract

        self._enter_scope()  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
        for body_stmt in stmt.body:
            self._lower_stmt(body_stmt)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
        self._leave_scope()  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract

    def _list_iterator_list_slot(
        self: _ListIteratorLoopHost, iter_var: MirVar, iterator_type: HirType
    ) -> MirVar:
        slot = self._current_func.new_var("list_iter_list_slot")  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
        slot.type = self._list_iterator_list_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
        self._copy_callable_storage_abi(slot, iter_var)  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return slot

    def _list_iterator_index_slot(
        self: _ListIteratorLoopHost, iter_var: MirVar, _iterator_type: HirType
    ) -> MirVar:
        slot = self._current_func.new_var("list_iter_index_slot")  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=1),
            )
        )
        return slot

    def _list_iterator_owned_slot(
        self: _ListIteratorLoopHost, iter_var: MirVar, _iterator_type: HirType
    ) -> MirVar:
        slot = self._current_func.new_var("list_iter_owned_slot")  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=2),
            )
        )
        return slot

    def _list_iterator_list_type(
        self: _ListIteratorLoopHost, iterator_type: HirType
    ) -> HirType:
        from cyc.hir.nodes import HirListType

        return HirListType(inner=self._list_iterator_value_type(iterator_type))  # pyright: ignore[reportPrivateUsage]  # list iterator fragment calls shared lowering capabilities via host contract
