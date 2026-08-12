"""MIR lowering helpers for specialized dict view iteration."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirDictType,
    HirExpression,
    HirFor,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["DictViewLoweringMixin"]


class DictViewLoweringMixin:
    """Lower ``dict.values()`` / ``dict.items()`` borrowed views."""

    def _is_dict_view_type(self, typ: HirType | None) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name in {
            "dict.values",
            "dict.items",
        }

    def _dict_view_source_expr(self, expr: HirExpression) -> HirExpression:
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirAttr)
            and expr.callee.name in {"values", "items"}
            and not expr.args
            and not expr.kwargs
        ):
            raise TypeError("dict view iteration expects dict.values() or dict.items()")
        return expr.callee.obj

    def _lower_dict_view_expr(
        self,
        expr: HirCall,
    ) -> tuple[MirVar, HirUnresolvedType] | None:
        view_type = self._canonical_type(expr.resolved_type)
        if not self._is_dict_view_type(view_type):
            return None
        view_var = self._current_func.new_var("dict_view")
        view_var.type = self._dict_view_storage_type(view_type)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=view_var)
        )
        self._init_dict_view_storage(expr, view_var, view_type)
        return view_var, view_type

    def _init_dict_view_storage(
        self,
        expr: HirCall,
        view_var: MirVar,
        view_type: HirUnresolvedType | None = None,
    ) -> None:
        view_type = view_type or self._canonical_type(expr.resolved_type)
        if not self._is_dict_view_type(view_type):
            raise TypeError(
                f"dict view initializer expected dict view type, got {view_type}"
            )
        source_expr = self._dict_view_source_expr(expr)
        dict_var, _ = self._lower_expr(source_expr)
        self._copy_callable_storage_abi(view_var, dict_var)
        dict_slot = self._dict_view_dict_slot(view_var, view_type)
        self._copy_callable_storage_abi(dict_slot, dict_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=dict_var),
                rhs=MirOperand(kind="var", value=dict_slot),
            )
        )
        self._store_iterator_owned_flag(
            self._dict_view_owned_slot(view_var, view_type),
            self._iterator_source_is_owned(source_expr),
        )

    def _lower_dict_view_source(self, expr: HirExpression) -> MirVar:
        if isinstance(expr, HirCall):
            view_var, view_type = self._lower_dict_view_expr(expr)
            dict_var = self._load_dict_view_dict(view_var, view_type)
            return dict_var
        view_var = self._lower_lvalue_addr(expr)
        return self._load_dict_view_dict(
            view_var, self._canonical_type(expr.resolved_type)
        )

    def _dict_view_storage_type(self, typ: HirType) -> HirType:
        typ = self._canonical_type(typ)
        if self._is_dict_view_type(typ):
            storage = HirUnresolvedType(name=f"{typ.name}.view.storage")
            storage.dict_view_metadata.key = typ.dict_view_metadata.key
            storage.dict_view_metadata.value = typ.dict_view_metadata.value
            return storage
        return typ

    def _dict_view_dict_slot(
        self, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        slot = self._current_func.new_var("dict_view_dict_slot")
        slot.type = HirDictType(
            key=self._dict_view_key_type(view_type),
            value=self._dict_view_value_type(view_type),
        )
        self._copy_callable_storage_abi(slot, view_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=view_var),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return slot

    def _dict_view_owned_slot(
        self, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        slot = self._current_func.new_var("dict_view_owned_slot")
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=view_var),
                rhs=MirOperand(kind="const", value=1),
            )
        )
        return slot

    def _load_dict_view_dict(
        self, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        dict_slot = self._dict_view_dict_slot(view_var, view_type)
        dict_var = self._current_func.new_var("dict_view_dict")
        dict_var.type = HirDictType(
            key=self._dict_view_key_type(view_type),
            value=self._dict_view_value_type(view_type),
        )
        self._copy_callable_storage_abi(dict_var, view_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=dict_var,
                lhs=MirOperand(kind="var", value=dict_slot),
            )
        )
        return dict_var

    def _dict_view_key_type(self, view_type: HirUnresolvedType) -> HirType:
        key = view_type.dict_view_metadata.key
        if key is None:
            raise TypeError(f"{view_type} is missing its key type")
        return key

    def _dict_view_value_type(self, view_type: HirUnresolvedType) -> HirType:
        value = view_type.dict_view_metadata.value
        if value is None:
            raise TypeError(f"{view_type} is missing its value type")
        return value

    def _dict_view_iter_type(self, view_type: HirUnresolvedType) -> HirType:
        if view_type.name == "dict.values":
            return self._dict_view_value_type(view_type)
        return HirTupleType(
            elements=[
                self._dict_view_key_type(view_type),
                self._dict_view_value_type(view_type),
            ]
        )

    def _lower_for_dict_view(self, stmt: HirFor, view_type: HirUnresolvedType) -> None:
        if view_type.name == "dict.items" and len(stmt.targets) == 2:
            target_specs = [
                (stmt.targets[0], self._dict_view_key_type(view_type), "key"),
                (stmt.targets[1], self._dict_view_value_type(view_type), "dict_value"),
            ]
        else:
            target_specs = self._loop_value_target_specs(
                stmt.targets,
                self._dict_view_iter_type(view_type),
                f"for over {view_type.name} expects one target or tuple-arity targets",
            )
        dict_var = self._lower_dict_view_source(stmt.iterable)
        self._lower_dict_view_index_loop(
            stmt,
            dict_var,
            view_type,
            target_specs,
        )

    def _lower_for_enumerate_dict_view(
        self, stmt: HirFor, view_type: HirUnresolvedType
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError(f"enumerate({view_type.name}) expects two targets")
        dict_var = self._lower_dict_view_source(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_dict_view_index_loop(
            stmt,
            dict_var,
            view_type,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], self._dict_view_iter_type(view_type), "value"),
            ],
        )

    def _lower_dict_view_index_loop(
        self,
        stmt: HirFor,
        dict_var: MirVar,
        view_type: HirUnresolvedType,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        key_type = self._dict_view_key_type(view_type)
        value_type = self._dict_view_value_type(view_type)
        iter_type = self._dict_view_iter_type(view_type)

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        dict_callable_storage_abi = dict_var.callable_storage_abi
        value_metadata = self._project_dict_value_callable_metadata(
            dict_var, dict_callable_storage_abi
        )
        value_callable_abi = value_metadata["value_callable_abi"]
        value_list_elem_callable_abi = value_metadata["value_list_elem_callable_abi"]
        for target_name, target_type, source in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
            if self._dict_view_target_uses_clean_callable_value(
                view_type, target_type, source
            ):
                alloc.callable_abi = value_callable_abi
            if self._dict_view_target_uses_clean_callable_list_value(
                view_type, target_type, source
            ):
                self._apply_dict_value_callable_metadata(
                    alloc,
                    target_type,
                    value_list_elem_callable_abi=value_list_elem_callable_abi,
                )
            if (
                source == "value"
                and view_type.name == "dict.items"
                and isinstance(self._canonical_type(target_type), HirTupleType)
            ):
                alloc.tuple_elem_callable_abis = (None, value_callable_abi)
                alloc.tuple_elem_ref_inner_callable_abis = (
                    None,
                    value_metadata.get("value_ref_inner_callable_abi"),
                )
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc

        len_var = mf.new_var("dict_view_len")
        len_var.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DICT_LEN,
                dest=len_var,
                lhs=MirOperand(kind="var", value=dict_var),
            )
        )

        idx_alloc = mf.new_var("dict_view_idx_addr")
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

        cond_block = mf.new_block("for_dict_view_cond")
        body_block = mf.new_block("for_dict_view_body")
        step_block = mf.new_block("for_dict_view_step")
        merge_block = mf.new_block("for_dict_view_merge")
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block
        idx_val = mf.new_var("dict_view_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        cond_val = mf.new_var("dict_view_has_next")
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

        needs_key = view_type.name == "dict.items" or any(
            source == "key" for _, _, source in target_specs
        )
        key_var = (
            self._lower_dict_view_key(dict_var, key_type, idx_val)
            if needs_key
            else None
        )
        value_var = self._lower_dict_view_value(dict_var, value_type, idx_val)
        iter_var = value_var
        if view_type.name == "dict.items":
            iter_var = self._lower_dict_view_item_tuple(
                key_var, value_var, key_type, value_type, iter_type
            )

        for target_name, _, source in target_specs:
            if source == "key":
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
        self._store_loop_value_targets(target_specs, target_allocs, iter_var, iter_type)

        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

        self._lower_dict_view_step(step_block, idx_alloc, cond_block.label)
        self._current_block = merge_block
        self._loop_stack.pop()
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)

    def _lower_dict_view_key(
        self, dict_var: MirVar, key_type: HirType, idx_val: MirVar
    ) -> MirVar:
        key_addr = self._current_func.new_var("dict_view_key_addr")
        key_addr.type = key_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DICT_KEY_ADDR,
                dest=key_addr,
                lhs=MirOperand(kind="var", value=dict_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "key_type": key_type,
                        "index": idx_val,
                    },
                ),
            )
        )
        key_var = self._current_func.new_var("dict_view_key")
        key_var.type = key_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=key_var,
                lhs=MirOperand(kind="var", value=key_addr),
            )
        )
        return key_var

    def _lower_dict_view_value(
        self, dict_var: MirVar, value_type: HirType, idx_val: MirVar
    ) -> MirVar:
        dict_callable_storage_abi = dict_var.callable_storage_abi
        value_callable_storage_abi = self._dict_value_callable_storage_abi(
            dict_var, dict_callable_storage_abi
        )
        value_metadata = self._project_dict_value_callable_metadata(
            dict_var, dict_callable_storage_abi
        )
        value_addr = self._current_func.new_var("dict_view_value_addr")
        value_addr.type = value_type
        value_addr.callable_storage_abi = value_callable_storage_abi
        self._apply_dict_value_callable_metadata(
            value_addr,
            value_type,
            **value_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DICT_VALUE_ADDR,
                dest=value_addr,
                lhs=MirOperand(kind="var", value=dict_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "value_type": value_type,
                        "index": idx_val,
                        **value_metadata,
                        "callable_storage_abi": dict_callable_storage_abi,
                    },
                ),
            )
        )
        value_var = self._current_func.new_var("dict_view_value")
        value_var.type = value_type
        value_var.callable_storage_abi = value_callable_storage_abi
        self._apply_dict_value_callable_metadata(
            value_var,
            value_type,
            **value_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=value_addr),
            )
        )
        return value_var

    def _dict_view_target_uses_clean_callable_value(
        self,
        view_type: HirUnresolvedType,
        target_type: HirType,
        source: str,
    ) -> bool:
        return (
            view_type.name in {"dict.values", "dict.items"}
            and source in {"value", "dict_value"}
            and self._dict_value_callable_abi_for_clean_signature(
                HirDictType(
                    key=self._dict_view_key_type(view_type),
                    value=self._dict_view_value_type(view_type),
                )
            )
            == "clean"
        )

    def _dict_view_target_uses_clean_callable_list_value(
        self,
        view_type: HirUnresolvedType,
        target_type: HirType,
        source: str,
    ) -> bool:
        return (
            view_type.name in {"dict.values", "dict.items"}
            and source in {"value", "dict_value"}
            and self._dict_value_list_elem_callable_abi_for_clean_signature(
                HirDictType(
                    key=self._dict_view_key_type(view_type),
                    value=self._dict_view_value_type(view_type),
                )
            )
            == "clean"
        )

    def _lower_dict_view_item_tuple(
        self,
        key_var: MirVar,
        value_var: MirVar,
        key_type: HirType,
        value_type: HirType,
        iter_type: HirType,
    ) -> MirVar:
        iter_var = self._current_func.new_var("dict_view_item")
        iter_var.type = iter_type
        value_callable_storage_abi = value_var.callable_storage_abi
        iter_var.callable_storage_abi = (
            CallableStorageAbi.tuple((None, value_callable_storage_abi))
            if value_callable_storage_abi is not None
            else None
        )
        iter_var.tuple_elem_callable_abis = (
            None,
            value_var.callable_abi,
        )
        iter_var.tuple_elem_ref_inner_callable_abis = (
            None,
            value_var.ref_inner_callable_abi,
        )
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=iter_var)
        )
        key_elem = self._current_func.new_var("dict_view_item_key")
        key_elem.type = key_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=key_elem,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=key_var),
                rhs=MirOperand(kind="var", value=key_elem),
            )
        )
        value_elem = self._current_func.new_var("dict_view_item_value")
        value_elem.type = value_type
        value_elem.callable_storage_abi = value_callable_storage_abi
        value_elem.callable_abi = value_var.callable_abi
        value_elem.ref_inner_callable_abi = value_var.ref_inner_callable_abi
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=value_elem,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=1),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="var", value=value_elem),
            )
        )
        return iter_var

    def _lower_dict_view_step(
        self,
        step_block: MirBasicBlock,
        idx_alloc: MirVar,
        cond_label: str,
    ) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        step_idx = self._current_func.new_var("dict_view_idx")
        step_idx.type = int64_type
        self._current_block = step_block
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=step_idx,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        one = self._current_func.new_var("one")
        one.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=one,
                lhs=MirOperand(kind="const", value=1, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            )
        )
        next_idx = self._current_func.new_var("dict_view_next_idx")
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
            lhs=MirOperand(kind="const", value=cond_label),
        )
