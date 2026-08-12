"""MIR lowering for index-based list loop forms."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirDictType,
    HirFor,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["ListIndexLoopLoweringMixin"]


class ListIndexLoopLoweringMixin:
    """Lower list iteration to index loops over the list runtime."""

    def _lower_for_list(self, stmt: HirFor, list_type: HirListType) -> None:
        """Lower `for x in list[T]` to an index loop over the list runtime."""
        list_var, _ = self._lower_expr(stmt.iterable)
        self._lower_list_index_loop(
            stmt,
            list_type,
            list_var,
            self._loop_value_target_specs(
                stmt.targets,
                list_type.inner,
                "for over list expects one target or tuple-arity targets",
            ),
        )

    def _lower_for_enumerate_list(self, stmt: HirFor, list_type: HirListType) -> None:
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

    def _lower_list_index_loop(
        self,
        stmt: HirFor,
        list_type: HirListType,
        list_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        list_callable_storage_abi = list_var.callable_storage_abi
        elem_callable_storage_abi = self._list_element_callable_storage_abi(
            list_var, list_callable_storage_abi
        )
        elem_metadata = self._project_list_element_callable_metadata(
            list_var, list_callable_storage_abi
        )
        elem_callable_abi = elem_metadata["elem_callable_abi"]
        elem_list_elem_callable_abi = elem_metadata["elem_list_elem_callable_abi"]
        elem_tuple_elem_callable_abis = elem_metadata["elem_tuple_elem_callable_abis"]
        elem_tuple_elem_list_elem_callable_abis = elem_metadata[
            "elem_tuple_elem_list_elem_callable_abis"
        ]
        elem_tuple_elem_tuple_elem_callable_abis = elem_metadata[
            "elem_tuple_elem_tuple_elem_callable_abis"
        ]
        elem_tuple_elem_dict_value_callable_abis = elem_metadata[
            "elem_tuple_elem_dict_value_callable_abis"
        ]
        elem_dict_value_callable_abi = elem_metadata["elem_dict_value_callable_abi"]
        elem_dict_value_list_elem_callable_abi = elem_metadata[
            "elem_dict_value_list_elem_callable_abi"
        ]
        elem_dict_value_tuple_elem_callable_abis = elem_metadata[
            "elem_dict_value_tuple_elem_callable_abis"
        ]
        elem_dict_value_tuple_elem_list_elem_callable_abis = elem_metadata[
            "elem_dict_value_tuple_elem_list_elem_callable_abis"
        ]
        elem_dict_value_tuple_elem_tuple_elem_callable_abis = elem_metadata[
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
        ]
        elem_dict_value_tuple_elem_dict_value_callable_abis = elem_metadata[
            "elem_dict_value_tuple_elem_dict_value_callable_abis"
        ]
        elem_ref_inner_callable_abi = elem_metadata["elem_ref_inner_callable_abi"]
        tuple_list_abis = elem_tuple_elem_list_elem_callable_abis
        tuple_tuple_abis = elem_tuple_elem_tuple_elem_callable_abis
        tuple_dict_abis = elem_tuple_elem_dict_value_callable_abis
        dict_list_abi = elem_dict_value_list_elem_callable_abi
        dict_tuple_abis = elem_dict_value_tuple_elem_callable_abis
        dict_tuple_list_abis = elem_dict_value_tuple_elem_list_elem_callable_abis
        dict_tuple_tuple_abis = elem_dict_value_tuple_elem_tuple_elem_callable_abis
        dict_tuple_dict_abis = elem_dict_value_tuple_elem_dict_value_callable_abis
        for target_name, target_type, source in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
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
                self._apply_list_element_callable_metadata(
                    alloc,
                    target_type,
                    elem_list_elem_callable_abi="clean",
                )
            if source == "value" and elem_ref_inner_callable_abi is not None:
                self._apply_list_element_callable_metadata(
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
        len_var = mf.new_var("list_len")
        len_var.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LIST_LEN,
                dest=len_var,
                lhs=MirOperand(kind="var", value=list_var),
            )
        )

        idx_alloc = mf.new_var("list_idx_addr")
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

        cond_block = mf.new_block("for_list_cond")
        body_block = mf.new_block("for_list_body")
        step_block = mf.new_block("for_list_step")
        merge_block = mf.new_block("for_list_merge")
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block
        idx_val = mf.new_var("list_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        cond_val = mf.new_var("list_has_next")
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
        elem_addr = mf.new_var("list_iter_elem")
        elem_addr.type = list_type.inner
        elem_addr.callable_storage_abi = elem_callable_storage_abi
        self._apply_list_element_callable_metadata(
            elem_addr,
            list_type.inner,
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
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LIST_GET_ADDR,
                dest=elem_addr,
                lhs=MirOperand(kind="var", value=list_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "elem_type": list_type.inner,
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
        elem_val.type = list_type.inner
        elem_val.callable_storage_abi = elem_callable_storage_abi
        self._apply_list_element_callable_metadata(
            elem_val,
            list_type.inner,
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
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=elem_val,
                lhs=MirOperand(kind="var", value=elem_addr),
            )
        )
        self._store_loop_value_targets(
            target_specs, target_allocs, elem_val, list_type.inner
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
        step_idx = mf.new_var("list_idx")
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
        next_idx = mf.new_var("list_next_idx")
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
