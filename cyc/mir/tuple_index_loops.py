"""MIR lowering for statically-unrolled tuple loop forms."""

from __future__ import annotations

from cyc.hir.nodes import HirFor, HirFuncType, HirPrimitiveType, HirTupleType, HirType, HirVariantType, PrimitiveKind
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class TupleIndexLoopLoweringMixin:
    """Lower tuple iteration by statically replaying the loop body."""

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

    def _lower_tuple_static_loop(
        self,
        stmt: HirFor,
        tuple_type: HirTupleType,
        tuple_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ):
        """Lower tuple iteration by statically replaying the body for each element."""
        if not tuple_type.elements:
            return
        mf = self._current_func
        merge_block = mf.new_block("for_tuple_merge")
        iter_blocks = [mf.new_block(f"for_tuple_body{idx}") for idx, _ in enumerate(tuple_type.elements)]
        loop_info = self._loop_info(merge_block.label, merge_block.label)
        self._loop_stack.append(loop_info)

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, source in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
            if self._tuple_loop_target_callable_abi(tuple_var, tuple_type, target_type, source) == "clean":
                alloc.callable_abi = "clean"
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
                elem_callable_abi = self._tuple_loop_element_callable_abi(tuple_var, idx)
                elem_addr.callable_abi = elem_callable_abi
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.GEP,
                    dest=elem_addr,
                    lhs=MirOperand(kind='var', value=tuple_var),
                    rhs=MirOperand(kind='const', value=idx),
                ))
                elem_val = self._current_func.new_var("tuple_iter_value")
                elem_val.type = elem_type
                elem_val.callable_abi = elem_callable_abi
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

    def _tuple_loop_target_callable_abi(
        self,
        tuple_var: MirVar,
        tuple_type: HirTupleType,
        target_type: HirType,
        source: str,
    ) -> str | None:
        if source != "value" or not isinstance(self._canonical_type(target_type), HirFuncType):
            return None
        elem_callable_abis = getattr(tuple_var, "tuple_elem_callable_abis", None)
        if elem_callable_abis is None or len(elem_callable_abis) < len(tuple_type.elements):
            return None
        for index, elem_type in enumerate(tuple_type.elements):
            if not isinstance(self._canonical_type(elem_type), HirFuncType):
                return None
            if elem_callable_abis[index] != "clean":
                return None
        return "clean"

    def _tuple_loop_element_callable_abi(self, tuple_var: MirVar, index: int) -> str | None:
        elem_callable_abis = getattr(tuple_var, "tuple_elem_callable_abis", None)
        if elem_callable_abis is None or index >= len(elem_callable_abis):
            return None
        return elem_callable_abis[index]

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
