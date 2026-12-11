"""MIR lowering for statically-unrolled tuple loop forms."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast

from cyc.hir.nodes import (
    HirCall,
    HirFor,
    HirPrimitiveType,
    HirStatement,
    HirTupleType,
    HirType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.cleanup_contract import CleanupLoopInfo
    from cyc.mir.tuple_contract import TupleLoweringHost

    class _TupleIndexLoopHost(TupleLoweringHost, Protocol):
        """Declare additional loop host capabilities consumed by tuple index loop."""

        _loop_stack: list[CleanupLoopInfo]

        def _loop_info(
            self, merge_label: str, continue_label: str
        ) -> CleanupLoopInfo: ...

        def _bind_loop_target(
            self, name: str, target_type: HirType
        ) -> tuple[MirVar | None, MirVar]: ...

        def _restore_loop_target(self, name: str, old_binding: MirVar | None) -> None: ...

        def _enter_scope(self) -> None: ...

        def _leave_scope(self) -> None: ...

        def _lower_stmt(self, statement: HirStatement) -> None: ...

        def _variant_member_index(
            self, variant_type: HirVariantType, value_type: HirType
        ) -> int | None: ...

        def _lower_tuple_static_loop(
            self,
            stmt: HirFor,
            tuple_type: HirTupleType,
            tuple_var: MirVar,
            target_specs: list[tuple[str, HirType, str]],
        ) -> None: ...

        def _tuple_loop_target_callable_storage_abi(
            self,
            tuple_var: MirVar,
            tuple_type: HirTupleType,
            target_type: HirType,
            source: str,
        ) -> CallableStorageAbi | None: ...

        def _tuple_loop_element_callable_storage_abi(
            self,
            tuple_callable_storage_abi: CallableStorageAbi | None,
            index: int,
        ) -> CallableStorageAbi | None: ...

else:

    class _TupleIndexLoopHost:
        """Static host placeholder not instantiated at runtime."""

__all__: list[str] = ["TupleIndexLoopLoweringMixin"]


class TupleIndexLoopLoweringMixin:
    """Lower tuple iteration by statically replaying the loop body."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Match property setter contract parameter name

    def _lower_for_tuple(
        self: _TupleIndexLoopHost, stmt: HirFor, tuple_type: HirTupleType
    ) -> None:
        """Lower tuple iteration by statically unrolling the body."""
        if len(stmt.targets) != 1:
            raise TypeError("for over tuple expects one target")
        if not tuple_type.elements:
            return

        tuple_var = self._lower_lvalue_addr(stmt.iterable)  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
        value_type = (
            stmt.target_declarations[0].resolved_type
            if stmt.target_declarations
            else tuple_type.elements[0]
        )
        value_type = value_type or tuple_type.elements[0]
        self._lower_tuple_static_loop(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
            stmt,
            tuple_type,
            tuple_var,
            [(stmt.targets[0], value_type, "value")],
        )

    def _lower_for_enumerate_tuple(
        self: _TupleIndexLoopHost, stmt: HirFor, tuple_type: HirTupleType
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(tuple) expects two targets")
        tuple_var = self._lower_lvalue_addr(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
            cast(HirCall, stmt.iterable).args[0]
        )
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        target_decls = stmt.target_declarations
        value_type = (
            target_decls[1].resolved_type
            if len(target_decls) >= 2
            else (
                tuple_type.elements[0]
                if tuple_type.elements
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            )
        )
        value_type = value_type or tuple_type.elements[0]
        self._lower_tuple_static_loop(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
            stmt,
            tuple_type,
            tuple_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], value_type, "value"),
            ],
        )

    def _lower_tuple_static_loop(
        self: _TupleIndexLoopHost,
        stmt: HirFor,
        tuple_type: HirTupleType,
        tuple_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        """Lower tuple iteration by statically replaying the body for each element."""
        if not tuple_type.elements:
            return
        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
        merge_block = mf.new_block("for_tuple_merge")
        iter_blocks = [
            mf.new_block(f"for_tuple_body{idx}")
            for idx, _ in enumerate(tuple_type.elements)
        ]
        loop_info = self._loop_info(merge_block.label, merge_block.label)  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
        self._loop_stack.append(loop_info)  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, source in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
            target_callable_storage_abi = self._tuple_loop_target_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                tuple_var,
                tuple_type,
                target_type,
                source,
            )
            alloc.callable_storage_abi = target_callable_storage_abi
            self._apply_projected_callable_storage_metadata(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                alloc,
                target_type,
                project_callable_storage_fields_for_abi(target_callable_storage_abi),
            )
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=iter_blocks[0].label),
        )
        try:
            for idx, elem_type in enumerate(tuple_type.elements):
                self._current_block = iter_blocks[idx]  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                next_label = (
                    iter_blocks[idx + 1].label
                    if idx + 1 < len(iter_blocks)
                    else merge_block.label
                )
                loop_info["continue"] = next_label
                elem_addr = self._current_func.new_var("tuple_iter_elem")  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                elem_addr.type = elem_type
                tuple_callable_storage_abi = tuple_var.callable_storage_abi
                elem_addr.callable_storage_abi = (
                    self._tuple_loop_element_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                        tuple_callable_storage_abi, idx
                    )
                )
                elem_metadata = self._project_tuple_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                    tuple_var, idx, tuple_callable_storage_abi
                )
                self._apply_projected_callable_storage_metadata(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                    elem_addr, elem_type, elem_metadata
                )
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                    MirInstr(
                        opcode=Opcode.GEP,
                        dest=elem_addr,
                        lhs=MirOperand(kind="var", value=tuple_var),
                        rhs=MirOperand(kind="const", value=idx),
                    )
                )
                elem_val = self._current_func.new_var("tuple_iter_value")  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                elem_val.type = elem_type
                self._copy_callable_storage_abi(elem_val, elem_addr)  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                    MirInstr(
                        opcode=Opcode.LOAD,
                        dest=elem_val,
                        lhs=MirOperand(kind="var", value=elem_addr),
                    )
                )
                for target_name, _, source in target_specs:
                    if source == "index":
                        index_val = self._current_func.new_var("tuple_iter_index")  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                        index_val.type = int64_type
                        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                            MirInstr(
                                opcode=Opcode.ADD,
                                dest=index_val,
                                lhs=MirOperand(
                                    kind="const", value=idx, type=int64_type
                                ),
                                rhs=MirOperand(kind="const", value=0, type=int64_type),
                            )
                        )
                        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                            MirInstr(
                                opcode=Opcode.STORE,
                                lhs=MirOperand(kind="var", value=index_val),
                                rhs=MirOperand(
                                    kind="var", value=target_allocs[target_name]
                                ),
                            )
                        )
                    elif source == "value":
                        value_to_store = self._coerce_tuple_iter_value(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                            elem_val,
                            elem_type,
                            cast(HirType | None, target_allocs[target_name].type),
                        )
                        if value_to_store is elem_val:
                            self._copy_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                                target_allocs[target_name], elem_val
                            )
                        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                            MirInstr(
                                opcode=Opcode.STORE,
                                lhs=MirOperand(kind="var", value=value_to_store),
                                rhs=MirOperand(
                                    kind="var", value=target_allocs[target_name]
                                ),
                            )
                        )

                self._enter_scope()  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                for body_stmt in stmt.body:
                    self._lower_stmt(body_stmt)  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                self._leave_scope()  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                if self._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                    self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                        opcode=Opcode.BR,
                        lhs=MirOperand(kind="const", value=next_label),
                    )
        finally:
            _ = self._loop_stack.pop()  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
            for target_name, old_binding in reversed(old_bindings):
                self._restore_loop_target(target_name, old_binding)  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract

    def _tuple_loop_target_callable_storage_abi(
        self: _TupleIndexLoopHost,
        tuple_var: MirVar,
        tuple_type: HirTupleType,
        target_type: HirType,
        source: str,
    ) -> CallableStorageAbi | None:
        if source != "value":
            return None
        tuple_callable_storage_abi = tuple_var.callable_storage_abi
        if (
            tuple_callable_storage_abi is None
            or tuple_callable_storage_abi.kind != "tuple"
            or not self._callable_storage_has_child_coverage(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                tuple_callable_storage_abi, "tuple", len(tuple_type.elements)
            )
        ):
            return None
        child_abis: list[CallableStorageAbi | None] = []
        for index, elem_type in enumerate(tuple_type.elements):
            if not self._types_match(elem_type, target_type):  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                return None
            child_abis.append(
                self._tuple_child_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
                    tuple_callable_storage_abi, index
                )
            )
        if not child_abis:
            return None
        first_child = child_abis[0]
        if first_child is None:
            return None
        if not all(child == first_child for child in child_abis):
            return None
        return first_child

    def _tuple_loop_element_callable_storage_abi(
        self: _TupleIndexLoopHost,
        tuple_callable_storage_abi: CallableStorageAbi | None,
        index: int,
    ) -> CallableStorageAbi | None:
        if (
            tuple_callable_storage_abi is None
            or tuple_callable_storage_abi.kind != "tuple"
        ):
            return None
        return self._tuple_child_callable_storage_abi(tuple_callable_storage_abi, index)  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract

    def _coerce_tuple_iter_value(
        self: _TupleIndexLoopHost,
        value: MirVar,
        value_type: HirType,
        target_type: HirType | None,
    ) -> MirVar:
        target_type = self._canonical_type(target_type)  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
        if not isinstance(target_type, HirVariantType):
            return value
        selected_index = self._variant_member_index(target_type, value_type)  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
        if selected_index is None:
            raise TypeError(
                f"Cannot store tuple element {value_type} in loop target {target_type}"
            )
        variant_var = self._current_func.new_var("tuple_iter_variant")  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
        variant_var.type = target_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple index loop fragment calls shared lowering via narrow host contract
            MirInstr(
                opcode=Opcode.VARIANT_NEW,
                dest=variant_var,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": target_type,
                        "selected_index": selected_index,
                        "value_type": value_type,
                        "callable_storage_abi": value.callable_storage_abi,
                        "tuple_elem_callable_abis": value.tuple_elem_callable_abis,
                        "tuple_elem_tuple_elem_callable_abis": (
                            value.tuple_elem_tuple_elem_callable_abis
                        ),
                    },
                ),
            )
        )
        return variant_var
