"""MIR lowering for index-based loop forms."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirFor,
    HirListType,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class IndexLoopLoweringMixin:
    """Lower list, array, and tuple loops that can be indexed statically."""

    def _lower_for_list(self, stmt: HirFor, list_type: HirListType):
        """Lower `for x in list[T]` to an index loop over the list runtime."""
        if len(stmt.targets) != 1:
            raise TypeError("for over list expects one target")
        list_var, _ = self._lower_expr(stmt.iterable)
        self._lower_list_index_loop(
            stmt,
            list_type,
            list_var,
            [(stmt.targets[0], list_type.inner, "value")],
        )

    def _lower_for_enumerate_list(self, stmt: HirFor, list_type: HirListType):
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(list) expects two targets")
        list_var, _ = self._lower_expr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_list_index_loop(
            stmt,
            list_type,
            list_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], list_type.inner, "value"),
            ],
        )

    def _lower_for_enumerate_array(self, stmt: HirFor, array_type: HirArrayType):
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(array) expects two targets")
        array_var = self._lower_lvalue_addr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_array_index_loop(
            stmt,
            array_type,
            array_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], array_type.inner, "value"),
            ],
        )

    def _lower_for_enumerate_tuple(self, stmt: HirFor, tuple_type: HirTupleType):
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(tuple) expects two targets")
        tuple_var = self._lower_lvalue_addr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        target_decls = getattr(stmt, "_target_decls", None) or []
        value_type = target_decls[1].resolved_type if len(target_decls) >= 2 else (
            tuple_type.elements[0] if tuple_type.elements else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._lower_tuple_static_loop(
            stmt,
            tuple_type,
            tuple_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], value_type, "value"),
            ],
        )

    def _lower_list_index_loop(self, stmt: HirFor, list_type: HirListType, list_var: MirVar, target_specs: list[tuple[str, HirType, str]]):
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        len_var = mf.new_var("list_len")
        len_var.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LIST_LEN,
            dest=len_var,
            lhs=MirOperand(kind='var', value=list_var),
        ))

        idx_alloc = mf.new_var("list_idx_addr")
        idx_alloc.type = int64_type
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc))
        zero = self._zero_value(mf, int64_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=zero),
            rhs=MirOperand(kind='var', value=idx_alloc),
        ))

        cond_block = mf.new_block("for_list_cond")
        body_block = mf.new_block("for_list_body")
        step_block = mf.new_block("for_list_step")
        merge_block = mf.new_block("for_list_merge")
        self._loop_stack.append({'merge': merge_block.label, 'continue': step_block.label})

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = cond_block
        idx_val = mf.new_var("list_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=idx_val,
            lhs=MirOperand(kind='var', value=idx_alloc),
        ))
        cond_val = mf.new_var("list_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_LT,
            dest=cond_val,
            lhs=MirOperand(kind='var', value=idx_val),
            rhs=MirOperand(kind='var', value=len_var),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind='var', value=cond_val),
            rhs=MirOperand(kind='const', value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block
        for target_name, _, source in target_specs:
            if source == "index":
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=idx_val),
                    rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                ))
        elem_addr = mf.new_var("list_iter_elem")
        elem_addr.type = list_type.inner
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LIST_GET_ADDR,
            dest=elem_addr,
            lhs=MirOperand(kind='var', value=list_var),
            rhs=MirOperand(kind='const', value={
                "elem_type": list_type.inner,
                "index": idx_val,
            }),
        ))
        elem_val = mf.new_var("list_iter_value")
        elem_val.type = list_type.inner
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=elem_val,
            lhs=MirOperand(kind='var', value=elem_addr),
        ))
        for target_name, _, source in target_specs:
            if source == "value":
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=elem_val),
                    rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                ))

        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind='const', value=step_block.label),
            )

        self._current_block = step_block
        step_idx = mf.new_var("list_idx")
        step_idx.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=step_idx,
            lhs=MirOperand(kind='var', value=idx_alloc),
        ))
        one = mf.new_var("one")
        one.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=one,
            lhs=MirOperand(kind='const', value=1, type=int64_type),
            rhs=MirOperand(kind='const', value=0, type=int64_type),
        ))
        next_idx = mf.new_var("list_next_idx")
        next_idx.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=next_idx,
            lhs=MirOperand(kind='var', value=step_idx),
            rhs=MirOperand(kind='var', value=one),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=next_idx),
            rhs=MirOperand(kind='var', value=idx_alloc),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = merge_block
        self._loop_stack.pop()
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)

    def _lower_for_array(self, stmt: HirFor, array_type: HirArrayType):
        """Lower `for x in array[T, N]` to a fixed-size index loop."""
        if len(stmt.targets) != 1:
            raise TypeError("for over array expects one target")
        array_var = self._lower_lvalue_addr(stmt.iterable)
        self._lower_array_index_loop(
            stmt,
            array_type,
            array_var,
            [(stmt.targets[0], array_type.inner, "value")],
        )

    def _lower_array_index_loop(self, stmt: HirFor, array_type: HirArrayType, array_var: MirVar, target_specs: list[tuple[str, HirType, str]]):
        """Lower array iteration to a fixed-size index loop."""
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        idx_alloc = mf.new_var("array_idx_addr")
        idx_alloc.type = int64_type
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc))
        zero = self._zero_value(mf, int64_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=zero),
            rhs=MirOperand(kind='var', value=idx_alloc),
        ))

        cond_block = mf.new_block("for_array_cond")
        body_block = mf.new_block("for_array_body")
        step_block = mf.new_block("for_array_step")
        merge_block = mf.new_block("for_array_merge")
        self._loop_stack.append({'merge': merge_block.label, 'continue': step_block.label})

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = cond_block
        idx_val = mf.new_var("array_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=idx_val,
            lhs=MirOperand(kind='var', value=idx_alloc),
        ))
        cond_val = mf.new_var("array_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_LT,
            dest=cond_val,
            lhs=MirOperand(kind='var', value=idx_val),
            rhs=MirOperand(kind='const', value=self._array_size(array_type), type=int64_type),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind='var', value=cond_val),
            rhs=MirOperand(kind='const', value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block
        for target_name, _, source in target_specs:
            if source == "index":
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=idx_val),
                    rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                ))
        elem_addr = mf.new_var("array_iter_elem")
        elem_addr.type = array_type.inner
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.GEP,
            dest=elem_addr,
            lhs=MirOperand(kind='var', value=array_var),
            rhs=MirOperand(kind='var', value=idx_val),
        ))
        elem_val = mf.new_var("array_iter_value")
        elem_val.type = array_type.inner
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=elem_val,
            lhs=MirOperand(kind='var', value=elem_addr),
        ))
        for target_name, _, source in target_specs:
            if source == "value":
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=elem_val),
                    rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                ))

        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind='const', value=step_block.label),
            )

        self._current_block = step_block
        step_idx = mf.new_var("array_idx")
        step_idx.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=step_idx,
            lhs=MirOperand(kind='var', value=idx_alloc),
        ))
        one = mf.new_var("one")
        one.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=one,
            lhs=MirOperand(kind='const', value=1, type=int64_type),
            rhs=MirOperand(kind='const', value=0, type=int64_type),
        ))
        next_idx = mf.new_var("array_next_idx")
        next_idx.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=next_idx,
            lhs=MirOperand(kind='var', value=step_idx),
            rhs=MirOperand(kind='var', value=one),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=next_idx),
            rhs=MirOperand(kind='var', value=idx_alloc),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = merge_block
        self._loop_stack.pop()
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)

    def _lower_for_tuple(self, stmt: HirFor, tuple_type: HirTupleType):
        """Lower tuple iteration by statically unrolling the body."""
        if len(stmt.targets) != 1:
            raise TypeError("for over tuple expects one target")
        if not tuple_type.elements:
            return

        tuple_var = self._lower_lvalue_addr(stmt.iterable)
        value_type = getattr(stmt, "_target_decls", [None])[0].resolved_type if getattr(stmt, "_target_decls", None) else tuple_type.elements[0]
        self._lower_tuple_static_loop(
            stmt,
            tuple_type,
            tuple_var,
            [(stmt.targets[0], value_type, "value")],
        )

    def _lower_tuple_static_loop(self, stmt: HirFor, tuple_type: HirTupleType, tuple_var: MirVar, target_specs: list[tuple[str, HirType, str]]):
        """Lower tuple iteration by statically replaying the body for each element."""
        if not tuple_type.elements:
            return
        mf = self._current_func
        merge_block = mf.new_block("for_tuple_merge")
        iter_blocks = [mf.new_block(f"for_tuple_body{idx}") for idx, _ in enumerate(tuple_type.elements)]
        loop_info = {'merge': merge_block.label, 'continue': merge_block.label}
        self._loop_stack.append(loop_info)

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=iter_blocks[0].label),
        )
        try:
            for idx, elem_type in enumerate(tuple_type.elements):
                self._current_block = iter_blocks[idx]
                next_label = iter_blocks[idx + 1].label if idx + 1 < len(iter_blocks) else merge_block.label
                loop_info['continue'] = next_label
                elem_addr = self._current_func.new_var("tuple_iter_elem")
                elem_addr.type = elem_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.GEP,
                    dest=elem_addr,
                    lhs=MirOperand(kind='var', value=tuple_var),
                    rhs=MirOperand(kind='const', value=idx),
                ))
                elem_val = self._current_func.new_var("tuple_iter_value")
                elem_val.type = elem_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LOAD,
                    dest=elem_val,
                    lhs=MirOperand(kind='var', value=elem_addr),
                ))
                for target_name, _, source in target_specs:
                    if source == "index":
                        index_val = self._current_func.new_var("tuple_iter_index")
                        index_val.type = int64_type
                        self._current_block.instructions.append(MirInstr(
                            opcode=Opcode.ADD,
                            dest=index_val,
                            lhs=MirOperand(kind='const', value=idx, type=int64_type),
                            rhs=MirOperand(kind='const', value=0, type=int64_type),
                        ))
                        self._current_block.instructions.append(MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind='var', value=index_val),
                            rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                        ))
                    elif source == "value":
                        value_to_store = self._coerce_tuple_iter_value(elem_val, elem_type, target_allocs[target_name].type)
                        self._current_block.instructions.append(MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind='var', value=value_to_store),
                            rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                        ))

                self._enter_scope()
                for body_stmt in stmt.body:
                    self._lower_stmt(body_stmt)
                self._leave_scope()
                if self._current_block.terminator is None:
                    self._current_block.terminator = MirInstr(
                        opcode=Opcode.BR,
                        lhs=MirOperand(kind='const', value=next_label),
                    )
        finally:
            self._loop_stack.pop()
            for target_name, old_binding in reversed(old_bindings):
                self._restore_loop_target(target_name, old_binding)
        self._current_block = merge_block

    def _coerce_tuple_iter_value(self, value_var: MirVar, value_type: HirType, target_type: HirType | None) -> MirVar:
        target_type = self._canonical_type(target_type)
        if not isinstance(target_type, HirVariantType):
            return value_var
        selected_index = self._variant_member_index(target_type, value_type)
        if selected_index is None:
            raise TypeError(f"Cannot store tuple element {value_type} in loop target {target_type}")
        variant_var = self._current_func.new_var("tuple_iter_variant")
        variant_var.type = target_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VARIANT_NEW,
            dest=variant_var,
            lhs=MirOperand(kind='var', value=value_var),
            rhs=MirOperand(kind='const', value={
                "variant_type": target_type,
                "selected_index": selected_index,
                "value_type": value_type,
            }),
        ))
        return variant_var
