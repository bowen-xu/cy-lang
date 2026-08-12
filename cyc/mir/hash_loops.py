"""MIR lowering for hash-backed dict/set for-loops."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirDictType,
    HirFor,
    HirFuncType,
    HirPrimitiveType,
    HirSetType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["HashLoopLoweringMixin"]


class HashLoopLoweringMixin:
    """Lower dict/set loops over occupied hash slots."""

    def _lower_for_dict(self, stmt: HirFor, dict_type: HirDictType) -> None:
        """Lower `for key in dict[K, V]` to an index loop over occupied key slots."""
        dict_var, _ = self._lower_expr(stmt.iterable)
        self._lower_hash_index_loop(
            stmt=stmt,
            collection_var=dict_var,
            value_type=dict_type.key,
            target_specs=self._loop_value_target_specs(
                stmt.targets,
                dict_type.key,
                "for over dict expects one key target or tuple-arity key targets",
            ),
            len_opcode=Opcode.DICT_LEN,
            addr_opcode=Opcode.DICT_KEY_ADDR,
            addr_meta_key="key_type",
            value_prefix="dict",
        )

    def _lower_for_enumerate_dict(self, stmt: HirFor, dict_type: HirDictType) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(dict) expects two targets")
        dict_var, _ = self._lower_expr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_hash_index_loop(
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

    def _lower_for_set(self, stmt: HirFor, set_type: HirSetType) -> None:
        """Lower `for item in set[T]` to an index loop over occupied element slots."""
        set_var, _ = self._lower_expr(stmt.iterable)
        self._lower_hash_index_loop(
            stmt=stmt,
            collection_var=set_var,
            value_type=set_type.inner,
            target_specs=self._loop_value_target_specs(
                stmt.targets,
                set_type.inner,
                "for over set expects one element target or tuple-arity element targets",
            ),
            len_opcode=Opcode.SET_LEN,
            addr_opcode=Opcode.SET_ELEM_ADDR,
            addr_meta_key="elem_type",
            value_prefix="set",
        )

    def _lower_for_enumerate_set(self, stmt: HirFor, set_type: HirSetType) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(set) expects two targets")
        set_var, _ = self._lower_expr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_hash_index_loop(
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
        self,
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
        elem_metadata = (
            self._project_set_element_callable_metadata(
                collection_var, collection_callable_storage_abi
            )
            if addr_opcode == Opcode.SET_ELEM_ADDR
            else {}
        )
        value_callable_abi = elem_metadata.get("elem_callable_abi")
        value_callable_storage_abi = self._set_element_callable_storage_abi(
            collection_var, collection_callable_storage_abi
        )

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, source in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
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
                self._apply_list_element_callable_metadata(
                    alloc, target_type, **elem_metadata
                )
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc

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
        zero = self._zero_value(mf, int64_type)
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
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))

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

        self._current_block = body_block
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
            self._apply_list_element_callable_metadata(
                value_addr, value_type, **elem_metadata
            )
        addr_meta = {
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
            self._apply_list_element_callable_metadata(
                value_var, value_type, **elem_metadata
            )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=value_addr),
            )
        )
        self._store_loop_value_targets(
            target_specs, target_allocs, value_var, value_type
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
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = merge_block
        self._loop_stack.pop()
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)
