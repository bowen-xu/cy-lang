"""MIR lowering for hash-backed dict/set for-loops."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast

from cyc.hir.nodes import (
    HirCall,
    HirDictType,
    HirFor,
    HirFuncType,
    HirPrimitiveType,
    HirSetType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_helper_contract import CallableStorageMetadata
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.lower_host import LoweringHost

__all__: list[str] = ["HashLoopLoweringMixin"]


if TYPE_CHECKING:

    class _HashLoopHost(LoweringHost, Protocol):
        """Declare loop and callable capabilities consumed by hash-backed loop fragments."""

        _loop_stack: list[object]

        def _loop_info(self, merge_label: str, continue_label: str) -> object: ...
        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...
        def _bind_loop_target(
            self, name: str, target_type: HirType
        ) -> tuple[MirVar | None, MirVar]: ...
        def _restore_loop_target(self, name: str, old_binding: MirVar | None) -> None: ...
        def _loop_value_target_specs(
            self,
            targets: list[str],
            value_type: HirType,
            error_message: str,
        ) -> list[tuple[str, HirType, str]]: ...
        def _set_element_callable_storage_abi(
            self,
            set_var: MirVar | None,
            set_callable_storage_abi: CallableStorageAbi | None = None,
        ) -> CallableStorageAbi | None: ...
        def _apply_list_element_callable_metadata(
            self,
            target: MirVar,
            target_type: HirType | None,
            **metadata: object,
        ) -> None: ...
        def _store_loop_value_targets(
            self,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
            value: MirVar,
            value_type: HirType,
        ) -> None: ...
        def _lower_hash_index_loop(self, **kwargs: object) -> None: ...
        def _prepare_hash_index_targets(self, **kwargs: object) -> tuple[
            list[tuple[str, MirVar | None]], dict[str, MirVar]
        ]: ...
        def _build_hash_index_cfg(
            self, **kwargs: object
        ) -> tuple[
            MirVar,
            MirVar,
            MirBasicBlock,
            MirBasicBlock,
            MirBasicBlock,
            MirBasicBlock,
        ]: ...
        def _lower_hash_index_body(self, **kwargs: object) -> None: ...
        def _advance_hash_index(self, **kwargs: object) -> None: ...

else:

    class _HashLoopHost:
        """Empty runtime base class; replaced by loop contract during static checking."""


class HashLoopLoweringMixin:
    """Lower dict/set loops over occupied hash slots."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Match parameter name of property setter contract

    def _lower_for_dict(
        self: _HashLoopHost, stmt: HirFor, dict_type: HirDictType
    ) -> None:
        """Lower `for key in dict[K, V]` to an index loop over occupied key slots."""
        dict_var, _ = self._lower_expr(stmt.iterable)
        self._lower_hash_index_loop(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
            stmt=stmt,
            collection_var=dict_var,
            value_type=dict_type.key,
            target_specs=self._loop_value_target_specs(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
                stmt.targets,
                dict_type.key,
                "for over dict expects one key target or tuple-arity key targets",
            ),
            len_opcode=Opcode.DICT_LEN,
            addr_opcode=Opcode.DICT_KEY_ADDR,
            addr_meta_key="key_type",
            value_prefix="dict",
        )

    def _lower_for_enumerate_dict(
        self: _HashLoopHost, stmt: HirFor, dict_type: HirDictType
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(dict) expects two targets")
        if not isinstance(stmt.iterable, HirCall) or not stmt.iterable.args:
            raise TypeError("enumerate(dict) requires a call source")
        dict_var, _ = self._lower_expr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_hash_index_loop(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
            stmt=stmt,
            collection_var=dict_var,
            value_type=dict_type.key,
            target_specs=[
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], dict_type.key, "value"),
            ],
            len_opcode=Opcode.DICT_LEN,
            addr_opcode=Opcode.DICT_KEY_ADDR,
            addr_meta_key="key_type",
            value_prefix="dict",
        )

    def _lower_for_set(
        self: _HashLoopHost, stmt: HirFor, set_type: HirSetType
    ) -> None:
        """Lower `for item in set[T]` to an index loop over occupied element slots."""
        set_var, _ = self._lower_expr(stmt.iterable)
        self._lower_hash_index_loop(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
            stmt=stmt,
            collection_var=set_var,
            value_type=set_type.inner,
            target_specs=self._loop_value_target_specs(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
                stmt.targets,
                set_type.inner,
                "for over set expects one element target or tuple-arity element targets",
            ),
            len_opcode=Opcode.SET_LEN,
            addr_opcode=Opcode.SET_ELEM_ADDR,
            addr_meta_key="elem_type",
            value_prefix="set",
        )

    def _lower_for_enumerate_set(
        self: _HashLoopHost, stmt: HirFor, set_type: HirSetType
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(set) expects two targets")
        if not isinstance(stmt.iterable, HirCall) or not stmt.iterable.args:
            raise TypeError("enumerate(set) requires a call source")
        set_var, _ = self._lower_expr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_hash_index_loop(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
            stmt=stmt,
            collection_var=set_var,
            value_type=set_type.inner,
            target_specs=[
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], set_type.inner, "value"),
            ],
            len_opcode=Opcode.SET_LEN,
            addr_opcode=Opcode.SET_ELEM_ADDR,
            addr_meta_key="elem_type",
            value_prefix="set",
        )

    def _lower_hash_index_loop(
        self: _HashLoopHost,
        stmt: HirFor,
        collection_var: MirVar,
        value_type: HirType,
        target_specs: list[tuple[str, HirType, str]],
        len_opcode: Opcode,
        addr_opcode: Opcode,
        addr_meta_key: str,
        value_prefix: str,
    ) -> None:
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        collection_callable_storage_abi = (
            collection_var.callable_storage_abi
            if addr_opcode == Opcode.SET_ELEM_ADDR
            else None
        )
        elem_metadata: CallableStorageMetadata = (
            cast(
                CallableStorageMetadata,
                cast(
                    object,
                    self._project_set_element_callable_metadata(
                        collection_var, collection_callable_storage_abi
                    ),
                ),
            )
            if addr_opcode == Opcode.SET_ELEM_ADDR
            else {}
        )
        value_callable_abi = elem_metadata.get("elem_callable_abi")
        value_callable_storage_abi = self._set_element_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
            collection_var, collection_callable_storage_abi
        )

        old_bindings, target_allocs = self._prepare_hash_index_targets(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
            target_specs=target_specs,
            value_callable_abi=value_callable_abi,
            value_callable_storage_abi=value_callable_storage_abi,
            elem_metadata=elem_metadata,
        )

        (
            idx_alloc,
            idx_val,
            cond_block,
            body_block,
            step_block,
            merge_block,
        ) = self._build_hash_index_cfg(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
            mf=mf,
            collection_var=collection_var,
            len_opcode=len_opcode,
            value_prefix=value_prefix,
            int64_type=int64_type,
        )

        self._current_block = body_block
        self._lower_hash_index_body(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
            stmt=stmt,
            mf=mf,
            value_prefix=value_prefix,
            value_type=value_type,
            value_callable_abi=value_callable_abi,
            value_callable_storage_abi=value_callable_storage_abi,
            addr_opcode=addr_opcode,
            addr_meta_key=addr_meta_key,
            collection_var=collection_var,
            collection_callable_storage_abi=collection_callable_storage_abi,
            elem_metadata=elem_metadata,
            idx_val=idx_val,
            target_specs=target_specs,
            target_allocs=target_allocs,
        )
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

        self._current_block = step_block
        _ = self._advance_hash_index(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
            mf=mf,
            value_prefix=value_prefix,
            int64_type=int64_type,
            idx_alloc=idx_alloc,
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = merge_block
        _ = self._loop_stack.pop()  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
                target_name, old_binding
            )

    def _build_hash_index_cfg(
        self: _HashLoopHost,
        *,
        mf: MirFunction,
        collection_var: MirVar,
        len_opcode: Opcode,
        value_prefix: str,
        int64_type: HirType,
    ) -> tuple[
        MirVar,
        MirVar,
        MirBasicBlock,
        MirBasicBlock,
        MirBasicBlock,
        MirBasicBlock,
    ]:
        len_var = mf.new_var(f"{value_prefix}_len")
        len_var.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=len_opcode,
                dest=len_var,
                lhs=MirOperand(kind="var", value=collection_var),
            )
        )
        idx_alloc = mf.new_var(f"{value_prefix}_idx_addr")
        idx_alloc.type = int64_type
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc)
        )
        zero = self._zero_value(mf, int64_type)  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        cond_block = mf.new_block(f"for_{value_prefix}_cond")
        body_block = mf.new_block(f"for_{value_prefix}_body")
        step_block = mf.new_block(f"for_{value_prefix}_step")
        merge_block = mf.new_block(f"for_{value_prefix}_merge")
        self._loop_stack.append(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
            self._loop_info(merge_block.label, step_block.label)  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )
        self._current_block = cond_block
        idx_val = mf.new_var(f"{value_prefix}_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        cond_val = mf.new_var(f"{value_prefix}_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=cond_val,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(kind="var", value=len_var),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_val),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )
        return idx_alloc, idx_val, cond_block, body_block, step_block, merge_block

    def _prepare_hash_index_targets(
        self: _HashLoopHost,
        *,
        target_specs: list[tuple[str, HirType, str]],
        value_callable_abi: str | None,
        value_callable_storage_abi: CallableStorageAbi | None,
        elem_metadata: CallableStorageMetadata,
    ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]:
        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, source in target_specs:
            old_binding, alloc = self._bind_loop_target(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
                target_name, target_type
            )
            if source == "value" and (
                (
                    value_callable_abi == "clean"
                    and isinstance(self._canonical_type(target_type), HirFuncType)
                )
                or value_callable_storage_abi is not None
            ):
                if value_callable_abi == "clean" and isinstance(
                    self._canonical_type(target_type), HirFuncType
                ):
                    alloc.callable_abi = "clean"
                alloc.callable_storage_abi = value_callable_storage_abi
                self._apply_list_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
                    alloc, target_type, **elem_metadata
                )
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        return old_bindings, target_allocs

    def _lower_hash_index_body(
        self: _HashLoopHost,
        *,
        stmt: HirFor,
        mf: MirFunction,
        value_prefix: str,
        value_type: HirType,
        value_callable_abi: str | None,
        value_callable_storage_abi: CallableStorageAbi | None,
        addr_opcode: Opcode,
        addr_meta_key: str,
        collection_var: MirVar,
        collection_callable_storage_abi: CallableStorageAbi | None,
        elem_metadata: CallableStorageMetadata,
        idx_val: MirVar,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
    ) -> None:
        for target_name, _, source in target_specs:
            if source == "index":
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=idx_val),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    )
                )
        value_addr = mf.new_var(f"{value_prefix}_iter_addr")
        value_addr.type = value_type
        value_addr.callable_abi = value_callable_abi
        value_addr.callable_storage_abi = value_callable_storage_abi
        if addr_opcode == Opcode.SET_ELEM_ADDR:
            self._apply_list_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
                value_addr, value_type, **elem_metadata
            )
        addr_meta: dict[str, object] = {
            addr_meta_key: value_type,
            "index": idx_val,
        }
        if collection_callable_storage_abi is not None:
            addr_meta.update(elem_metadata)
            addr_meta["callable_storage_abi"] = collection_callable_storage_abi
        self._current_block.instructions.append(
            MirInstr(
                opcode=addr_opcode,
                dest=value_addr,
                lhs=MirOperand(kind="var", value=collection_var),
                rhs=MirOperand(kind="const", value=addr_meta),
            )
        )
        value_var = mf.new_var(f"{value_prefix}_iter_value")
        value_var.type = value_type
        value_var.callable_abi = value_callable_abi
        value_var.callable_storage_abi = value_callable_storage_abi
        if addr_opcode == Opcode.SET_ELEM_ADDR:
            self._apply_list_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
                value_var, value_type, **elem_metadata
            )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=value_addr),
            )
        )
        self._store_loop_value_targets(  # pyright: ignore[reportPrivateUsage]  # Narrow hash-loop host contract
            target_specs, target_allocs, value_var, value_type
        )

        self._enter_scope()
        for body_stmt in stmt.body:
            self._lower_stmt(body_stmt)
        self._leave_scope()

    def _advance_hash_index(
        self,
        *,
        mf: MirFunction,
        value_prefix: str,
        int64_type: HirType,
        idx_alloc: MirVar,
    ) -> None:
        step_idx = mf.new_var(f"{value_prefix}_idx")
        step_idx.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=step_idx,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        one = mf.new_var("one")
        one.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=one,
                lhs=MirOperand(kind="const", value=1, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            )
        )
        next_idx = mf.new_var(f"{value_prefix}_next_idx")
        next_idx.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=next_idx,
                lhs=MirOperand(kind="var", value=step_idx),
                rhs=MirOperand(kind="var", value=one),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=next_idx),
                rhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
