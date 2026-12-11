"""MIR lowering for saved dict view iterator objects."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.hir.nodes import (
    HirCall,
    HirFor,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.hir.type_nodes import HirIteratorTypeMetadata
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupLoopInfo
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.ir import MirFunction
    from cyc.mir.lower_host import LoweringHost

__all__: list[str] = ["DictViewIteratorLoweringMixin"]


def _dict_view_iterator_type_name(iterator_type: HirType) -> str:
    """Return the concrete type name holding the iterator and reject unresolved types."""

    if not isinstance(iterator_type, HirUnresolvedType):
        raise TypeError("dict view iterator lowering requires an unresolved iterator type")
    return iterator_type.name


if TYPE_CHECKING:

    class _DictViewIteratorHost(LoweringHost, Protocol):
        """Declare the loop and metadata capabilities consumed by the dict-view iterator fragment."""

        _current_func: MirFunction
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        _cleanup_vars: list[object]
        _loop_stack: list[CleanupLoopInfo]

        def _iterator_type_metadata(self, typ: HirType) -> HirIteratorTypeMetadata: ...
        def _dict_view_iterator_value_type(self, typ: HirType) -> HirType: ...
        def _loop_value_target_specs(
            self,
            targets: list[str],
            value_type: HirType,
            error_message: str,
        ) -> list[tuple[str, HirType, str]]: ...
        @override
        def _project_dict_value_callable_metadata(
            self,
            dict_var: MirVar | None,
            dict_callable_storage_abi: CallableStorageAbi | None = None,
        ) -> dict[str, object]: ...
        def _apply_dict_value_callable_metadata(
            self,
            target: MirVar,
            target_type: HirType | None,
            **metadata: object,
        ) -> None: ...
        def _bind_loop_target(
            self, name: str, target_type: HirType
        ) -> tuple[MirVar | None, MirVar]: ...
        def _restore_loop_target(self, name: str, old_binding: MirVar | None) -> None: ...
        def _loop_info(self, merge_label: str, continue_label: str) -> CleanupLoopInfo: ...
        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...
        def _load_int64(self, slot: MirVar, name: str) -> MirVar: ...
        def _increment_int64_slot(self, slot: MirVar, name: str) -> None: ...
        def _lower_dict_view_value(
            self, dict_var: MirVar, value_type: HirType, index: MirVar
        ) -> MirVar: ...
        def _lower_dict_view_key(
            self, dict_var: MirVar, key_type: HirType, index: MirVar
        ) -> MirVar: ...
        def _lower_dict_view_item_tuple(
            self,
            key_var: MirVar,
            value_var: MirVar,
            key_type: HirType,
            value_type: HirType,
            yielded_type: HirType,
        ) -> MirVar: ...
        def _store_loop_value_targets(
            self,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
            value: MirVar,
            value_type: HirType,
        ) -> None: ...
        def _dict_value_callable_abi_for_clean_signature(
            self, dict_type: HirType | None
        ) -> str | None: ...
        def _dict_value_list_elem_callable_abi_for_clean_signature(
            self, dict_type: HirType | None
        ) -> str | None: ...
        def _lower_dict_view_iterator_loop(
            self,
            stmt: HirFor,
            iterator_type: HirType,
            iter_var: MirVar,
            target_specs: list[tuple[str, HirType, str]],
        ) -> None: ...
        def _prepare_dict_view_iterator_targets(
            self,
            iterator_type: HirType,
            iter_var: MirVar,
            target_specs: list[tuple[str, HirType, str]],
        ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]: ...
        def _initialize_dict_view_iterator_index(
            self,
            target_specs: list[tuple[str, HirType, str]],
            int64_type: HirPrimitiveType,
        ) -> MirVar | None: ...
        def _create_dict_view_iterator_blocks(
            self,
        ) -> tuple[MirBasicBlock, MirBasicBlock, MirBasicBlock, MirBasicBlock]: ...
        def _emit_dict_view_iterator_condition(
            self,
            iterator_type: HirType,
            iter_var: MirVar,
            cond_block: MirBasicBlock,
            body_block: MirBasicBlock,
            merge_block: MirBasicBlock,
            int64_type: HirPrimitiveType,
        ) -> tuple[MirVar, MirVar, MirVar]: ...
        def _emit_dict_view_iterator_body(self, *args: object) -> None: ...
        def _emit_dict_view_iterator_step(
            self,
            loop_index_alloc: MirVar | None,
            step_block: MirBasicBlock,
            cond_block: MirBasicBlock,
        ) -> None: ...
        def _dict_view_iterator_dict_slot(self, iter_var: MirVar) -> MirVar: ...
        def _dict_view_iterator_index_slot(self, iter_var: MirVar) -> MirVar: ...
        def _dict_view_iterator_dict_type(self, iterator_type: HirType) -> HirType: ...
        def _dict_view_iterator_target_uses_clean_callable_value(
            self, iterator_type: HirType, target_type: HirType, source: str
        ) -> bool: ...
        def _dict_view_iterator_target_uses_clean_callable_list_value(
            self, iterator_type: HirType, target_type: HirType, source: str
        ) -> bool: ...

else:

    class _DictViewIteratorHost:
        """Empty base class at runtime; replaced by the loop contract during static checking."""


class DictViewIteratorLoweringMixin:
    """Lower loops over `iter(dict.values())` and `iter(dict.items())`."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Keep parameter name compatible with property setter contract

    def _lower_for_dict_view_iterator(
        self: _DictViewIteratorHost, stmt: HirFor, iterator_type: HirType
    ) -> None:
        metadata = self._iterator_type_metadata(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
        key_type = metadata.key
        value_type = metadata.value
        if key_type is None or value_type is None:
            raise TypeError("dict view iterator metadata must define key and value types")
        iterator_name = _dict_view_iterator_type_name(iterator_type)
        if iterator_name == "dict.items.iterator" and len(stmt.targets) == 2:
            target_specs = [
                (stmt.targets[0], key_type, "key"),
                (stmt.targets[1], value_type, "dict_value"),
            ]
        else:
            target_specs = self._loop_value_target_specs(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                stmt.targets,
                self._dict_view_iterator_value_type(iterator_type),  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
                f"for over {iterator_name} expects one target or tuple-arity targets",
            )
        iter_var, _ = self._lower_expr(stmt.iterable)
        self._lower_dict_view_iterator_loop(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            stmt,
            iterator_type,
            iter_var,
            target_specs,
        )

    def _lower_for_enumerate_dict_view_iterator(
        self: _DictViewIteratorHost, stmt: HirFor, iterator_type: HirType
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError(
                f"enumerate({_dict_view_iterator_type_name(iterator_type)}) expects two targets"
            )
        if not isinstance(stmt.iterable, HirCall) or not stmt.iterable.args:
            raise TypeError("enumerate(dict view iterator) requires a call source")
        iter_var, _ = self._lower_expr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_dict_view_iterator_loop(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            stmt,
            iterator_type,
            iter_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (
                    stmt.targets[1],
                    self._dict_view_iterator_value_type(iterator_type),  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
                    "value",
                ),
            ],
        )

    def _lower_dict_view_iterator_loop(
        self: _DictViewIteratorHost,
        stmt: HirFor,
        iterator_type: HirType,
        iter_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        owns_temp_iter = (
            iter_var.owns_cleanup_resource("iterator")
            and not iter_var.cleanup_ownership_was_moved("iterator")
        )
        temp_slot: MirVar | None = None
        if owns_temp_iter:
            temp_slot = mf.new_var("temp_dict_view_iter_slot")
            temp_slot.type = iterator_type
            self._copy_callable_storage_abi(temp_slot, iter_var)
            entry = mf.entry_block or self._current_block  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            entry.instructions.insert(0, MirInstr(opcode=Opcode.ALLOCA, dest=temp_slot))
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=iter_var),
                    rhs=MirOperand(kind="var", value=temp_slot),
                )
            )
            self._register_owned_iterator(temp_slot.name, iterator_type)
        metadata = self._iterator_type_metadata(iterator_type)  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        key_type = metadata.key
        value_type = metadata.value
        yielded_type = self._dict_view_iterator_value_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract

        old_bindings, target_allocs = self._prepare_dict_view_iterator_targets(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            iterator_type,
            iter_var,
            target_specs,
        )
        loop_index_alloc = self._initialize_dict_view_iterator_index(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            target_specs,
            int64_type,
        )
        cond_block, body_block, step_block, merge_block = (
            self._create_dict_view_iterator_blocks()  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        )
        dict_var, idx_addr, idx_val = self._emit_dict_view_iterator_condition(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            iterator_type,
            iter_var,
            cond_block,
            body_block,
            merge_block,
            int64_type,
        )
        self._emit_dict_view_iterator_body(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            stmt,
            iterator_type,
            dict_var,
            idx_addr,
            idx_val,
            target_specs,
            target_allocs,
            loop_index_alloc,
            body_block,
            step_block,
            key_type,
            value_type,
            yielded_type,
        )
        self._emit_dict_view_iterator_step(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            loop_index_alloc,
            step_block,
            cond_block,
        )
        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        _ = self._loop_stack.pop()  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        if temp_slot is not None:
            self._emit_single_temp_cleanup(temp_slot.name)

    def _prepare_dict_view_iterator_targets(
        self: _DictViewIteratorHost,
        iterator_type: HirType,
        iter_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]:
        """Bind the saved-iterator loop target and propagate callable storage metadata."""

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        dict_callable_storage_abi = iter_var.callable_storage_abi
        value_metadata = self._project_dict_value_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            iter_var, dict_callable_storage_abi
        )
        value_callable_abi = cast(
            str | None, value_metadata["value_callable_abi"]
        )
        value_list_elem_callable_abi = cast(
            str | None, value_metadata["value_list_elem_callable_abi"]
        )
        for target_name, target_type, source in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            if self._dict_view_iterator_target_uses_clean_callable_value(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
                iterator_type, target_type, source
            ):
                alloc.callable_abi = value_callable_abi
            if self._dict_view_iterator_target_uses_clean_callable_list_value(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
                iterator_type, target_type, source
            ):
                self._apply_dict_value_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
                    alloc,
                    target_type,
                    value_list_elem_callable_abi=value_list_elem_callable_abi,
                )
            if (
                source == "value"
                and _dict_view_iterator_type_name(iterator_type) == "dict.items.iterator"
                and isinstance(self._canonical_type(target_type), HirTupleType)
            ):
                alloc.tuple_elem_callable_abis = (None, value_callable_abi)
                alloc.tuple_elem_ref_inner_callable_abis = (
                    None,
                    cast(
                        str | None,
                        value_metadata.get("value_ref_inner_callable_abi"),
                    ),
                )
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        return old_bindings, target_allocs

    def _initialize_dict_view_iterator_index(
        self: _DictViewIteratorHost,
        target_specs: list[tuple[str, HirType, str]],
        int64_type: HirPrimitiveType,
    ) -> MirVar | None:
        """Initialize an independent index for an enumerate saved-iterator loop."""

        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        loop_index_alloc: MirVar | None = None
        if any(source == "index" for _, _, source in target_specs):
            loop_index_alloc = mf.new_var("dict_view_iter_enum_idx_addr")
            loop_index_alloc.type = int64_type
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
                MirInstr(opcode=Opcode.ALLOCA, dest=loop_index_alloc)
            )
            zero = self._zero_value(mf, int64_type)  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=zero),
                    rhs=MirOperand(kind="var", value=loop_index_alloc),
                )
            )
        return loop_index_alloc

    def _create_dict_view_iterator_blocks(
        self: _DictViewIteratorHost,
    ) -> tuple[MirBasicBlock, MirBasicBlock, MirBasicBlock, MirBasicBlock]:
        """Create saved-iterator loop control-flow blocks and emit the entry branch."""

        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        cond_block = mf.new_block("for_dict_view_iter_cond")
        body_block = mf.new_block("for_dict_view_iter_body")
        step_block = mf.new_block("for_dict_view_iter_step")
        merge_block = mf.new_block("for_dict_view_iter_merge")
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract

        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )
        return cond_block, body_block, step_block, merge_block

    def _emit_dict_view_iterator_condition(
        self: _DictViewIteratorHost,
        iterator_type: HirType,
        iter_var: MirVar,
        cond_block: MirBasicBlock,
        body_block: MirBasicBlock,
        merge_block: MirBasicBlock,
        int64_type: HirPrimitiveType,
    ) -> tuple[MirVar, MirVar, MirVar]:
        """Emit the saved-iterator condition block and return the dict, index address, and value."""

        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        self._current_block = cond_block  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        dict_addr = self._dict_view_iterator_dict_slot(iter_var)  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        dict_var = mf.new_var("dict_view_iter_dict")
        dict_var.type = self._dict_view_iterator_dict_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        self._copy_callable_storage_abi(dict_var, iter_var)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=dict_var,
                lhs=MirOperand(kind="var", value=dict_addr),
            )
        )
        idx_addr = self._dict_view_iterator_index_slot(iter_var)  # pyright: ignore[reportPrivateUsage]  # narrow dict-view iterator host contract
        idx_val = mf.new_var("dict_view_iter_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_addr),
            )
        )
        len_var = mf.new_var("dict_view_iter_len")
        len_var.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
            MirInstr(
                opcode=Opcode.DICT_LEN,
                dest=len_var,
                lhs=MirOperand(kind="var", value=dict_var),
            )
        )
        cond_val = mf.new_var("dict_view_iter_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=cond_val,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(kind="var", value=len_var),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_val),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )
        return dict_var, idx_addr, idx_val

    def _emit_dict_view_iterator_body(
        self: _DictViewIteratorHost,
        stmt: HirFor,
        iterator_type: HirType,
        dict_var: MirVar,
        idx_addr: MirVar,
        idx_val: MirVar,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
        loop_index_alloc: MirVar | None,
        body_block: MirBasicBlock,
        step_block: MirBasicBlock,
        key_type: HirType,
        value_type: HirType,
        yielded_type: HirType,
    ) -> None:
        """Emit the current element, loop body, and implicit backedge for a saved iterator."""

        self._current_block = body_block  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
        if loop_index_alloc is not None:
            enum_idx = self._load_int64(loop_index_alloc, "dict_view_iter_enum_idx")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
            for target_name, _, source in target_specs:
                if source == "index":
                    self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                        MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind="var", value=enum_idx),
                            rhs=MirOperand(
                                kind="var", value=target_allocs[target_name]
                            ),
                        )
                    )

        value_var = self._lower_dict_view_value(dict_var, value_type, idx_val)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
        yielded_var = value_var
        key_var: MirVar | None = None
        if _dict_view_iterator_type_name(iterator_type) == "dict.items.iterator":
            key_var = self._lower_dict_view_key(dict_var, key_type, idx_val)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
            yielded_var = self._lower_dict_view_item_tuple(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                key_var, value_var, key_type, value_type, yielded_type
            )

        self._increment_int64_slot(idx_addr, "dict_view_iter_idx")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
        for target_name, _, source in target_specs:
            if source == "key":
                if key_var is None:
                    raise RuntimeError("dict.items iterator requires a lowered key")
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=key_var),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    )
                )
                continue
            if source == "dict_value":
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=value_var),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    )
                )
                continue
        self._store_loop_value_targets(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
            target_specs, target_allocs, yielded_var, yielded_type
        )

        self._enter_scope()
        for statement in stmt.body:
            self._lower_stmt(statement)
        self._leave_scope()
        if self._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

    def _emit_dict_view_iterator_step(
        self: _DictViewIteratorHost,
        loop_index_alloc: MirVar | None,
        step_block: MirBasicBlock,
        cond_block: MirBasicBlock,
    ) -> None:
        """Emit the enumerate step and backedge for a saved-iterator loop."""

        self._current_block = step_block  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
        if loop_index_alloc is not None:
            self._increment_int64_slot(loop_index_alloc, "dict_view_iter_enum_idx")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

    def _dict_view_iterator_dict_slot(
        self: _DictViewIteratorHost, iter_var: MirVar
    ) -> MirVar:
        slot = self._current_func.new_var("dict_view_iter_dict_slot")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
        slot.type = None
        self._copy_callable_storage_abi(slot, iter_var)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return slot

    def _dict_view_iterator_index_slot(
        self: _DictViewIteratorHost, iter_var: MirVar
    ) -> MirVar:
        slot = self._current_func.new_var("dict_view_iter_index_slot")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=1),
            )
        )
        return slot

    def _dict_view_iterator_owned_slot(
        self: _DictViewIteratorHost, iter_var: MirVar
    ) -> MirVar:
        slot = self._current_func.new_var("dict_view_iter_owned_slot")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=2),
            )
        )
        return slot

    def _dict_view_iterator_dict_type(
        self: _DictViewIteratorHost, iterator_type: HirType
    ) -> HirType:
        from cyc.hir.nodes import HirDictType

        metadata = self._iterator_type_metadata(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
        if metadata.key is None or metadata.value is None:
            raise TypeError("dict view iterator metadata must define key and value types")
        return HirDictType(key=metadata.key, value=metadata.value)

    def _dict_view_iterator_storage_type(
        self: _DictViewIteratorHost, iterator_type: HirType
    ) -> HirUnresolvedType:
        storage_type = HirUnresolvedType(
            name=f"{_dict_view_iterator_type_name(iterator_type)}.storage"
        )
        metadata = self._iterator_type_metadata(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
        storage_type.iterator_metadata.key = metadata.key
        storage_type.iterator_metadata.value = metadata.value
        return storage_type

    def _dict_view_iterator_target_uses_clean_callable_value(
        self: _DictViewIteratorHost,
        iterator_type: HirType,
        _target_type: HirType,
        source: str,
    ) -> bool:
        if (
            _dict_view_iterator_type_name(iterator_type) == "dict.values.iterator"
            and source == "value"
        ):
            return (
                self._dict_value_callable_abi_for_clean_signature(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                    self._dict_view_iterator_dict_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                )
                == "clean"
            )
        if (
            _dict_view_iterator_type_name(iterator_type) == "dict.items.iterator"
            and source == "dict_value"
        ):
            return (
                self._dict_value_callable_abi_for_clean_signature(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                    self._dict_view_iterator_dict_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                )
                == "clean"
            )
        return False

    def _dict_view_iterator_target_uses_clean_callable_list_value(
        self: _DictViewIteratorHost,
        iterator_type: HirType,
        _target_type: HirType,
        source: str,
    ) -> bool:
        if (
            _dict_view_iterator_type_name(iterator_type) == "dict.values.iterator"
            and source == "value"
        ):
            return (
                self._dict_value_list_elem_callable_abi_for_clean_signature(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                    self._dict_view_iterator_dict_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                )
                == "clean"
            )
        if (
            _dict_view_iterator_type_name(iterator_type) == "dict.items.iterator"
            and source == "dict_value"
        ):
            return (
                self._dict_value_list_elem_callable_abi_for_clean_signature(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                    self._dict_view_iterator_dict_type(iterator_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view iterator host contract
                )
                == "clean"
            )
        return False
