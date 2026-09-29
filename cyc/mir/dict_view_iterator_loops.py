"""MIR lowering for saved dict view iterator objects."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirFor,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["DictViewIteratorLoweringMixin"]


class DictViewIteratorLoweringMixin:
    """Lower loops over `iter(dict.values())` and `iter(dict.items())`."""

    def _lower_for_dict_view_iterator(
        self, stmt: HirFor, iterator_type: HirType
    ) -> None:
        metadata = self._iterator_type_metadata(iterator_type)
        if iterator_type.name == "dict.items.iterator" and len(stmt.targets) == 2:
            target_specs = [
                (stmt.targets[0], metadata.key, "key"),
                (stmt.targets[1], metadata.value, "dict_value"),
            ]
        else:
            target_specs = self._loop_value_target_specs(
                stmt.targets,
                self._dict_view_iterator_value_type(iterator_type),
                f"for over {iterator_type.name} expects one target or tuple-arity targets",
            )
        iter_var, _ = self._lower_expr(stmt.iterable)
        self._lower_dict_view_iterator_loop(
            stmt,
            iterator_type,
            iter_var,
            target_specs,
        )

    def _lower_for_enumerate_dict_view_iterator(
        self, stmt: HirFor, iterator_type: HirType
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError(f"enumerate({iterator_type.name}) expects two targets")
        iter_var, _ = self._lower_expr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_dict_view_iterator_loop(
            stmt,
            iterator_type,
            iter_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (
                    stmt.targets[1],
                    self._dict_view_iterator_value_type(iterator_type),
                    "value",
                ),
            ],
        )

    def _lower_dict_view_iterator_loop(
        self,
        stmt: HirFor,
        iterator_type: HirType,
        iter_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        metadata = self._iterator_type_metadata(iterator_type)
        key_type = metadata.key
        value_type = metadata.value
        yielded_type = self._dict_view_iterator_value_type(iterator_type)

        old_bindings, target_allocs = self._prepare_dict_view_iterator_targets(
            iterator_type,
            iter_var,
            target_specs,
        )
        loop_index_alloc = self._initialize_dict_view_iterator_index(
            target_specs,
            int64_type,
        )
        cond_block, body_block, step_block, merge_block = (
            self._create_dict_view_iterator_blocks()
        )
        dict_var, idx_addr, idx_val = self._emit_dict_view_iterator_condition(
            iterator_type,
            iter_var,
            cond_block,
            body_block,
            merge_block,
            int64_type,
        )
        self._emit_dict_view_iterator_body(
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
        self._emit_dict_view_iterator_step(
            loop_index_alloc,
            step_block,
            cond_block,
        )
        self._current_block = merge_block
        self._loop_stack.pop()
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)

    def _prepare_dict_view_iterator_targets(
        self,
        iterator_type: HirType,
        iter_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]:
        """绑定保存迭代器循环目标并传播 callable storage 元数据。"""

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        dict_callable_storage_abi = iter_var.callable_storage_abi
        value_metadata = self._project_dict_value_callable_metadata(
            iter_var, dict_callable_storage_abi
        )
        value_callable_abi = value_metadata["value_callable_abi"]
        value_list_elem_callable_abi = value_metadata["value_list_elem_callable_abi"]
        for target_name, target_type, source in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
            if self._dict_view_iterator_target_uses_clean_callable_value(
                iterator_type, target_type, source
            ):
                alloc.callable_abi = value_callable_abi
            if self._dict_view_iterator_target_uses_clean_callable_list_value(
                iterator_type, target_type, source
            ):
                self._apply_dict_value_callable_metadata(
                    alloc,
                    target_type,
                    value_list_elem_callable_abi=value_list_elem_callable_abi,
                )
            if (
                source == "value"
                and iterator_type.name == "dict.items.iterator"
                and isinstance(self._canonical_type(target_type), HirTupleType)
            ):
                alloc.tuple_elem_callable_abis = (None, value_callable_abi)
                alloc.tuple_elem_ref_inner_callable_abis = (
                    None,
                    value_metadata.get("value_ref_inner_callable_abi"),
            )
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        return old_bindings, target_allocs

    def _initialize_dict_view_iterator_index(
        self,
        target_specs: list[tuple[str, HirType, str]],
        int64_type: HirPrimitiveType,
    ) -> MirVar | None:
        """为 enumerate 保存迭代器循环初始化独立索引。"""

        mf = self._current_func
        loop_index_alloc: MirVar | None = None
        if any(source == "index" for _, _, source in target_specs):
            loop_index_alloc = mf.new_var("dict_view_iter_enum_idx_addr")
            loop_index_alloc.type = int64_type
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=loop_index_alloc)
            )
            zero = self._zero_value(mf, int64_type)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=zero),
                    rhs=MirOperand(kind="var", value=loop_index_alloc),
                )
            )
        return loop_index_alloc

    def _create_dict_view_iterator_blocks(
        self,
    ) -> tuple[MirBasicBlock, MirBasicBlock, MirBasicBlock, MirBasicBlock]:
        """创建保存迭代器循环控制流块并发射入口跳转。"""

        mf = self._current_func
        cond_block = mf.new_block("for_dict_view_iter_cond")
        body_block = mf.new_block("for_dict_view_iter_body")
        step_block = mf.new_block("for_dict_view_iter_step")
        merge_block = mf.new_block("for_dict_view_iter_merge")
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )
        return cond_block, body_block, step_block, merge_block

    def _emit_dict_view_iterator_condition(
        self,
        iterator_type: HirType,
        iter_var: MirVar,
        cond_block: MirBasicBlock,
        body_block: MirBasicBlock,
        merge_block: MirBasicBlock,
        int64_type: HirPrimitiveType,
    ) -> tuple[MirVar, MirVar, MirVar]:
        """发射保存迭代器条件块并返回 dict、索引地址和值。"""

        mf = self._current_func
        self._current_block = cond_block
        dict_addr = self._dict_view_iterator_dict_slot(iter_var)
        dict_var = mf.new_var("dict_view_iter_dict")
        dict_var.type = self._dict_view_iterator_dict_type(iterator_type)
        self._copy_callable_storage_abi(dict_var, iter_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=dict_var,
                lhs=MirOperand(kind="var", value=dict_addr),
            )
        )
        idx_addr = self._dict_view_iterator_index_slot(iter_var)
        idx_val = mf.new_var("dict_view_iter_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_addr),
            )
        )
        len_var = mf.new_var("dict_view_iter_len")
        len_var.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DICT_LEN,
                dest=len_var,
                lhs=MirOperand(kind="var", value=dict_var),
            )
        )
        cond_val = mf.new_var("dict_view_iter_has_next")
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
        return dict_var, idx_addr, idx_val

    def _emit_dict_view_iterator_body(
        self,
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
        """发射保存迭代器当前元素、循环体和隐式回边。"""

        self._current_block = body_block
        if loop_index_alloc is not None:
            enum_idx = self._load_int64(loop_index_alloc, "dict_view_iter_enum_idx")
            for target_name, _, source in target_specs:
                if source == "index":
                    self._current_block.instructions.append(
                        MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind="var", value=enum_idx),
                            rhs=MirOperand(
                                kind="var", value=target_allocs[target_name]
                            ),
                        )
                    )

        value_var = self._lower_dict_view_value(dict_var, value_type, idx_val)
        yielded_var = value_var
        key_var: MirVar | None = None
        if iterator_type.name == "dict.items.iterator":
            key_var = self._lower_dict_view_key(dict_var, key_type, idx_val)
            yielded_var = self._lower_dict_view_item_tuple(
                key_var, value_var, key_type, value_type, yielded_type
            )

        self._increment_int64_slot(idx_addr, "dict_view_iter_idx")
        for target_name, _, source in target_specs:
            if source == "key":
                if key_var is None:
                    raise RuntimeError("dict.items iterator requires a lowered key")
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=key_var),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    )
                )
                continue
            if source == "dict_value":
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=value_var),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    )
                )
                continue
        self._store_loop_value_targets(
            target_specs, target_allocs, yielded_var, yielded_type
        )

        self._enter_scope()
        for statement in stmt.body:
            self._lower_stmt(statement)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

    def _emit_dict_view_iterator_step(
        self,
        loop_index_alloc: MirVar | None,
        step_block: MirBasicBlock,
        cond_block: MirBasicBlock,
    ) -> None:
        """发射保存迭代器循环的 enumerate step 和回边。"""

        self._current_block = step_block
        if loop_index_alloc is not None:
            self._increment_int64_slot(loop_index_alloc, "dict_view_iter_enum_idx")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

    def _dict_view_iterator_dict_slot(self, iter_var: MirVar) -> MirVar:
        slot = self._current_func.new_var("dict_view_iter_dict_slot")
        slot.type = None
        self._copy_callable_storage_abi(slot, iter_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return slot

    def _dict_view_iterator_index_slot(self, iter_var: MirVar) -> MirVar:
        slot = self._current_func.new_var("dict_view_iter_index_slot")
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=1),
            )
        )
        return slot

    def _dict_view_iterator_owned_slot(self, iter_var: MirVar) -> MirVar:
        slot = self._current_func.new_var("dict_view_iter_owned_slot")
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=2),
            )
        )
        return slot

    def _dict_view_iterator_dict_type(self, iterator_type: HirType) -> HirType:
        from cyc.hir.nodes import HirDictType

        metadata = self._iterator_type_metadata(iterator_type)
        return HirDictType(key=metadata.key, value=metadata.value)

    def _dict_view_iterator_storage_type(
        self, iterator_type: HirType
    ) -> HirUnresolvedType:
        storage_type = HirUnresolvedType(name=f"{iterator_type.name}.storage")
        metadata = self._iterator_type_metadata(iterator_type)
        storage_type.iterator_metadata.key = metadata.key
        storage_type.iterator_metadata.value = metadata.value
        return storage_type

    def _dict_view_iterator_target_uses_clean_callable_value(
        self,
        iterator_type: HirType,
        target_type: HirType,
        source: str,
    ) -> bool:
        if (
            iterator_type.name == "dict.values.iterator"
            and source == "value"
        ):
            return (
                self._dict_value_callable_abi_for_clean_signature(
                    self._dict_view_iterator_dict_type(iterator_type)
                )
                == "clean"
            )
        if (
            iterator_type.name == "dict.items.iterator"
            and source == "dict_value"
        ):
            return (
                self._dict_value_callable_abi_for_clean_signature(
                    self._dict_view_iterator_dict_type(iterator_type)
                )
                == "clean"
            )
        return False

    def _dict_view_iterator_target_uses_clean_callable_list_value(
        self,
        iterator_type: HirType,
        target_type: HirType,
        source: str,
    ) -> bool:
        if (
            iterator_type.name == "dict.values.iterator"
            and source == "value"
        ):
            return (
                self._dict_value_list_elem_callable_abi_for_clean_signature(
                    self._dict_view_iterator_dict_type(iterator_type)
                )
                == "clean"
            )
        if (
            iterator_type.name == "dict.items.iterator"
            and source == "dict_value"
        ):
            return (
                self._dict_value_list_elem_callable_abi_for_clean_signature(
                    self._dict_view_iterator_dict_type(iterator_type)
                )
                == "clean"
            )
        return False
