"""MIR lowering for saved dict/set iterator objects."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.hir.nodes import (
    HirCall,
    HirDictType,
    HirExpression,
    HirFor,
    HirPrimitiveType,
    HirSetType,
    HirType,
    PrimitiveKind,
)
from cyc.hir.type_nodes import HirIteratorTypeMetadata
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupLoopInfo
from cyc.mir.expression_helper_contract import CallableStorageMetadata
from cyc.mir.hash_iterator_contract import HashIteratorSpec
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.lower_host import LoweringHost

__all__: list[str] = ["HashIteratorLoopLoweringMixin"]


if TYPE_CHECKING:

    class _HashIteratorLoopHost(LoweringHost, Protocol):
        """Declare loop and callable capabilities consumed by hash iterator fragments."""

        _current_func: MirFunction
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        _loop_stack: list[CleanupLoopInfo]

        @override
        def _lower_expr(self, expression: HirExpression) -> tuple[MirVar, HirType | None]: ...
        def _loop_value_target_specs(
            self,
            targets: list[str],
            value_type: HirType,
            error_message: str,
        ) -> list[tuple[str, HirType, str]]: ...
        def _loop_info(self, merge_label: str, continue_label: str) -> CleanupLoopInfo: ...
        def _bind_loop_target(
            self, name: str, target_type: HirType
        ) -> tuple[MirVar | None, MirVar]: ...
        def _restore_loop_target(self, name: str, old_binding: MirVar | None) -> None: ...
        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...
        def _load_int64(self, slot: MirVar, prefix: str) -> MirVar: ...
        def _increment_int64_slot(self, slot: MirVar, name: str) -> None: ...
        @override
        def _copy_callable_storage_abi(self, target: MirVar, source: MirVar | None) -> None: ...
        def _callable_storage_abi_for_clean_signature(
            self, typ: HirType | None
        ) -> CallableStorageAbi | None: ...
        @override
        def _project_set_element_callable_metadata(
            self,
            value: MirVar | None,
            storage_abi: CallableStorageAbi | None = None,
        ) -> dict[str, object]: ...
        def _set_element_callable_storage_abi(
            self,
            set_var: MirVar | None,
            set_callable_storage_abi: CallableStorageAbi | None = None,
        ) -> CallableStorageAbi | None: ...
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
        def _is_dict_iterator_type(self, typ: HirType | None) -> bool: ...
        def _is_set_iterator_type(self, typ: HirType | None) -> bool: ...
        def _dict_iterator_value_type(self, typ: HirType) -> HirType: ...
        def _set_iterator_value_type(self, typ: HirType) -> HirType: ...
        def _iterator_type_metadata(self, typ: HirType) -> HirIteratorTypeMetadata: ...
        def _lower_hash_iterator_loop(
            self,
            *,
            stmt: HirFor,
            iterator_type: HirType,
            iter_var: MirVar,
            target_specs: list[tuple[str, HirType, str]],
        ) -> None: ...
        def _lower_hash_iterator_condition(
            self,
            *,
            iterator_type: HirType,
            iter_var: MirVar,
            spec: HashIteratorSpec,
            mf: MirFunction,
            int64_type: HirType,
            body_block: MirBasicBlock,
            merge_block: MirBasicBlock,
        ) -> tuple[
            MirVar,
            MirVar,
            MirVar,
            CallableStorageAbi | None,
            CallableStorageMetadata,
        ]: ...
        def _prepare_hash_iterator_targets(
            self,
            target_specs: list[tuple[str, HirType, str]],
            spec: HashIteratorSpec,
            mf: MirFunction,
            int64_type: HirType,
        ) -> tuple[
            list[tuple[str, MirVar | None]], dict[str, MirVar], MirVar | None
        ]: ...
        def _lower_hash_iterator_body(
            self,
            *,
            stmt: HirFor,
            spec: HashIteratorSpec,
            mf: MirFunction,
            iter_var: MirVar,
            idx_addr: MirVar,
            idx_val: MirVar,
            collection_var: MirVar,
            collection_callable_storage_abi: CallableStorageAbi | None,
            elem_metadata: CallableStorageMetadata,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
            loop_index_alloc: MirVar | None,
        ) -> None: ...
        def _hash_iterator_collection_slot(
            self, iter_var: MirVar, iterator_type: HirType, spec: HashIteratorSpec
        ) -> MirVar: ...
        def _hash_iterator_index_slot(
            self, iter_var: MirVar, spec: HashIteratorSpec
        ) -> MirVar: ...
        def _hash_iterator_owned_slot(
            self, iter_var: MirVar, spec: HashIteratorSpec
        ) -> MirVar: ...
        def _hash_iterator_spec(self, iterator_type: HirType) -> HashIteratorSpec: ...
        def _hash_iterator_value_type(self, iterator_type: HirType) -> HirType: ...

else:

    class _HashIteratorLoopHost:
        """Empty runtime base class; replaced by loop contract during static checking."""


class HashIteratorLoopLoweringMixin:
    """Lower loops over `iter(dict[K, V])` and `iter(set[T])` state objects."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Match parameter name for property setter contract

    def _lower_for_hash_iterator(
        self: _HashIteratorLoopHost, stmt: HirFor, iterator_type: HirType
    ) -> None:
        iter_var, _ = self._lower_expr(stmt.iterable)  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
        value_type = self._hash_iterator_value_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
        self._lower_hash_iterator_loop(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
            stmt=stmt,
            iterator_type=iterator_type,
            iter_var=iter_var,
            target_specs=self._loop_value_target_specs(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
                stmt.targets,
                value_type,
                "for over hash iterator expects one target or tuple-arity targets",
            ),
        )

    def _lower_for_enumerate_hash_iterator(
        self: _HashIteratorLoopHost, stmt: HirFor, iterator_type: HirType
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(hash iterator) expects two targets")
        if not isinstance(stmt.iterable, HirCall) or not stmt.iterable.args:
            raise TypeError("enumerate(hash iterator) requires a call source")
        iter_var, _ = self._lower_expr(stmt.iterable.args[0])  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        value_type = self._hash_iterator_value_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
        self._lower_hash_iterator_loop(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            stmt=stmt,
            iterator_type=iterator_type,
            iter_var=iter_var,
            target_specs=[
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], value_type, "value"),
            ],
        )

    def _lower_hash_iterator_loop(
        self: _HashIteratorLoopHost,
        stmt: HirFor,
        iterator_type: HirType,
        iter_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        spec = self._hash_iterator_spec(iterator_type)  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
        owns_temp_iter = (
            iter_var.owns_cleanup_resource("iterator")
            and not iter_var.cleanup_ownership_was_moved("iterator")
        )
        temp_slot: MirVar | None = None
        if owns_temp_iter:
            temp_slot = mf.new_var(f"temp_{spec.prefix}_iter_slot")
            temp_slot.type = iterator_type
            self._copy_callable_storage_abi(temp_slot, iter_var)  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            entry = mf.entry_block or self._current_block  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            entry.instructions.insert(0, MirInstr(opcode=Opcode.ALLOCA, dest=temp_slot))
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=iter_var),
                    rhs=MirOperand(kind="var", value=temp_slot),
                )
            )
            self._register_owned_iterator(temp_slot.name, iterator_type)
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

        old_bindings, target_allocs, loop_index_alloc = (
            self._prepare_hash_iterator_targets(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
                target_specs, spec, mf, int64_type
            )
        )

        cond_block = mf.new_block(f"for_{spec.prefix}_iter_cond")
        body_block = mf.new_block(f"for_{spec.prefix}_iter_body")
        step_block = mf.new_block(f"for_{spec.prefix}_iter_step")
        merge_block = mf.new_block(f"for_{spec.prefix}_iter_merge")
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract

        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
        (
            collection_var,
            idx_addr,
            idx_val,
            collection_callable_storage_abi,
            elem_metadata,
        ) = self._lower_hash_iterator_condition(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            iterator_type=iterator_type,
            iter_var=iter_var,
            spec=spec,
            mf=mf,
            int64_type=int64_type,
            body_block=body_block,
            merge_block=merge_block,
        )

        self._current_block = body_block  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
        self._lower_hash_iterator_body(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            stmt=stmt,
            spec=spec,
            mf=mf,
            iter_var=iter_var,
            idx_addr=idx_addr,
            idx_val=idx_val,
            collection_var=collection_var,
            collection_callable_storage_abi=collection_callable_storage_abi,
            elem_metadata=elem_metadata,
            target_specs=target_specs,
            target_allocs=target_allocs,
            loop_index_alloc=loop_index_alloc,
        )
        if self._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

        self._current_block = step_block  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
        if loop_index_alloc is not None:
            self._increment_int64_slot(loop_index_alloc, f"{spec.prefix}_iter_enum_idx")  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
        _ = self._loop_stack.pop()  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
        if temp_slot is not None:
            self._emit_single_temp_cleanup(temp_slot.name)

    def _lower_hash_iterator_condition(
        self: _HashIteratorLoopHost,
        *,
        iterator_type: HirType,
        iter_var: MirVar,
        spec: HashIteratorSpec,
        mf: MirFunction,
        int64_type: HirType,
        body_block: MirBasicBlock,
        merge_block: MirBasicBlock,
    ) -> tuple[
        MirVar,
        MirVar,
        MirVar,
        CallableStorageAbi | None,
        CallableStorageMetadata,
    ]:
        collection_addr = self._hash_iterator_collection_slot(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            iter_var, iterator_type, spec
        )
        collection_callable_storage_abi = iter_var.callable_storage_abi
        collection_var = mf.new_var(f"{spec.prefix}_iter_collection")
        collection_var.type = spec.collection_type
        if (
            spec.addr_opcode == Opcode.SET_ELEM_ADDR
            and collection_callable_storage_abi is None
        ):
            collection_callable_storage_abi = (
                self._callable_storage_abi_for_clean_signature(spec.collection_type)  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            )
        collection_var.callable_storage_abi = collection_callable_storage_abi
        elem_metadata: CallableStorageMetadata = (
            cast(
                CallableStorageMetadata,
                cast(
                    object,
                    self._project_set_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
                        iter_var, collection_callable_storage_abi
                    ),
                ),
            )
            if spec.addr_opcode == Opcode.SET_ELEM_ADDR
            else {}
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=collection_var,
                lhs=MirOperand(kind="var", value=collection_addr),
            )
        )
        idx_addr = self._hash_iterator_index_slot(iter_var, spec)  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
        idx_val = mf.new_var(f"{spec.prefix}_iter_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_addr),
            )
        )
        len_var = mf.new_var(f"{spec.prefix}_iter_len")
        len_var.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            MirInstr(
                opcode=spec.len_opcode,
                dest=len_var,
                lhs=MirOperand(kind="var", value=collection_var),
            )
        )
        cond_val = mf.new_var(f"{spec.prefix}_iter_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=cond_val,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(kind="var", value=len_var),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_val),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )
        return (
            collection_var,
            idx_addr,
            idx_val,
            collection_callable_storage_abi,
            elem_metadata,
        )

    def _prepare_hash_iterator_targets(
        self: _HashIteratorLoopHost,
        target_specs: list[tuple[str, HirType, str]],
        spec: HashIteratorSpec,
        mf: MirFunction,
        int64_type: HirType,
    ) -> tuple[
        list[tuple[str, MirVar | None]],
        dict[str, MirVar],
        MirVar | None,
    ]:
        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc

        loop_index_alloc = None
        if any(source == "index" for _, _, source in target_specs):
            loop_index_alloc = mf.new_var(f"{spec.prefix}_iter_enum_idx_addr")
            loop_index_alloc.type = int64_type
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
                MirInstr(opcode=Opcode.ALLOCA, dest=loop_index_alloc)
            )
            zero = self._zero_value(mf, int64_type)  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=zero),
                    rhs=MirOperand(kind="var", value=loop_index_alloc),
                )
            )
        return old_bindings, target_allocs, loop_index_alloc

    def _lower_hash_iterator_body(
        self: _HashIteratorLoopHost,
        *,
        stmt: HirFor,
        spec: HashIteratorSpec,
        mf: MirFunction,
        iter_var: MirVar,
        idx_addr: MirVar,
        idx_val: MirVar,
        collection_var: MirVar,
        collection_callable_storage_abi: CallableStorageAbi | None,
        elem_metadata: CallableStorageMetadata,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
        loop_index_alloc: MirVar | None,
    ) -> None:
        if loop_index_alloc is not None:
            enum_idx = self._load_int64(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
                loop_index_alloc, f"{spec.prefix}_iter_enum_idx"
            )
            for target_name, _, source in target_specs:
                if source == "index":
                    self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
                        MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind="var", value=enum_idx),
                            rhs=MirOperand(
                                kind="var", value=target_allocs[target_name]
                            ),
                        )
                    )

        value_addr = mf.new_var(f"{spec.prefix}_iter_addr")
        value_addr.type = spec.value_type
        value_callable_storage_abi = (
            self._set_element_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
                iter_var, collection_callable_storage_abi
            )
            if spec.addr_opcode == Opcode.SET_ELEM_ADDR
            else None
        )
        value_addr.callable_storage_abi = value_callable_storage_abi
        if spec.addr_opcode == Opcode.SET_ELEM_ADDR:
            self._apply_list_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
                value_addr, spec.value_type, **elem_metadata
            )
        addr_meta: dict[str, object] = {
            spec.addr_meta_key: spec.value_type,
            "index": idx_val,
        }
        if collection_callable_storage_abi is not None:
            addr_meta.update(elem_metadata)
            addr_meta["callable_storage_abi"] = collection_callable_storage_abi
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow hash-iterator host contract
            MirInstr(
                opcode=spec.addr_opcode,
                dest=value_addr,
                lhs=MirOperand(kind="var", value=collection_var),
                rhs=MirOperand(kind="const", value=addr_meta),
            )
        )
        value_var = mf.new_var(f"{spec.prefix}_iter_value")
        value_var.type = spec.value_type
        value_var.callable_storage_abi = value_callable_storage_abi
        if spec.addr_opcode == Opcode.SET_ELEM_ADDR:
            self._apply_list_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
                value_var, spec.value_type, **elem_metadata
            )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=value_addr),
            )
        )
        self._increment_int64_slot(idx_addr, f"{spec.prefix}_iter_idx")  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
        self._store_loop_value_targets(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
            target_specs, target_allocs, value_var, spec.value_type
        )

        self._enter_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
        for body_stmt in stmt.body:
            self._lower_stmt(body_stmt)  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
        self._leave_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract

    def _hash_iterator_collection_slot(
        self: _HashIteratorLoopHost,
        iter_var: MirVar,
        _iterator_type: HirType,
        spec: HashIteratorSpec,
    ) -> MirVar:
        slot = self._current_func.new_var(f"{spec.prefix}_iter_collection_slot")  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
        slot.type = spec.collection_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return slot

    def _hash_iterator_index_slot(
        self: _HashIteratorLoopHost,
        iter_var: MirVar,
        spec: HashIteratorSpec,
    ) -> MirVar:
        slot = self._current_func.new_var(f"{spec.prefix}_iter_index_slot")  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=1),
            )
        )
        return slot

    def _hash_iterator_owned_slot(
        self: _HashIteratorLoopHost,
        iter_var: MirVar,
        spec: HashIteratorSpec,
    ) -> MirVar:
        slot = self._current_func.new_var(f"{spec.prefix}_iter_owned_slot")  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=2),
            )
        )
        return slot

    def _hash_iterator_spec(
        self: _HashIteratorLoopHost, iterator_type: HirType
    ) -> HashIteratorSpec:
        if self._is_dict_iterator_type(iterator_type):  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
            value_type = self._dict_iterator_value_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
            return HashIteratorSpec(
                prefix="dict",
                collection_type=HirDictType(
                    key=value_type,
                    value=cast(
                        HirType, self._iterator_type_metadata(iterator_type).value  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
                    ),
                ),
                value_type=value_type,
                len_opcode=Opcode.DICT_LEN,
                addr_opcode=Opcode.DICT_KEY_ADDR,
                addr_meta_key="key_type",
            )
        if self._is_set_iterator_type(iterator_type):  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
            value_type = self._set_iterator_value_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
            return HashIteratorSpec(
                prefix="set",
                collection_type=HirSetType(inner=value_type),
                value_type=value_type,
                len_opcode=Opcode.SET_LEN,
                addr_opcode=Opcode.SET_ELEM_ADDR,
                addr_meta_key="elem_type",
            )
        raise TypeError(f"Unsupported hash iterator type {iterator_type}")

    def _hash_iterator_value_type(
        self: _HashIteratorLoopHost, iterator_type: HirType
    ) -> HirType:
        if self._is_dict_iterator_type(iterator_type):  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
            return self._dict_iterator_value_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
        if self._is_set_iterator_type(iterator_type):  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
            return self._set_iterator_value_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow hash-iterator host contract
        raise TypeError(f"Unsupported hash iterator type {iterator_type}")
