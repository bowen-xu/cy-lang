"""MIR lowering for index-based list loop forms."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.hir.nodes import (
    HirCall,
    HirDictType,
    HirFor,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupLoopInfo
from cyc.mir.expression_helper_contract import CallableStorageMetadata
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.lower_host import LoweringHost

__all__: list[str] = ["ListIndexLoopLoweringMixin"]


@dataclass(slots=True)
class _ListIndexLoopState:
    """Store shared bindings and callable metadata across list index loop stages."""

    old_bindings: list[tuple[str, MirVar | None]]
    target_allocs: dict[str, MirVar]
    list_callable_storage_abi: CallableStorageAbi | None
    elem_callable_storage_abi: CallableStorageAbi | None
    elem_metadata: CallableStorageMetadata


if TYPE_CHECKING:

    class _ListIndexLoopHost(LoweringHost, Protocol):
        """Declare loop and callable capabilities consumed by index loop stages."""

        _loop_stack: list[CleanupLoopInfo]
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...

        def _lower_list_index_loop(
            self,
            stmt: HirFor,
            list_type: HirListType,
            list_var: MirVar,
            target_specs: list[tuple[str, HirType, str]],
        ) -> None: ...

        def _loop_value_target_specs(
            self,
            targets: list[str],
            value_type: HirType,
            error_message: str,
        ) -> list[tuple[str, HirType, str]]: ...

        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...

        def _loop_info(self, merge_label: str, continue_label: str) -> CleanupLoopInfo: ...

        def _bind_loop_target(
            self,
            name: str,
            target_type: HirType,
        ) -> tuple[MirVar | None, MirVar]: ...

        def _restore_loop_target(self, name: str, old_binding: MirVar | None) -> None: ...

        def _store_loop_value_targets(
            self,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
            value: MirVar,
            value_type: HirType,
        ) -> None: ...

        def _list_element_callable_storage_abi(
            self,
            list_var: MirVar,
            list_callable_storage_abi: CallableStorageAbi | None,
        ) -> CallableStorageAbi | None: ...

        def _apply_list_element_callable_metadata(
            self,
            value: MirVar,
            value_type: HirType,
            **metadata: object,
        ) -> None: ...

        def _prepare_list_index_loop_state(
            self,
            list_var: MirVar,
            target_specs: list[tuple[str, HirType, str]],
            list_callable_storage_abi: CallableStorageAbi | None,
        ) -> _ListIndexLoopState: ...

        def _apply_list_index_target_metadata(
            self,
            alloc: MirVar,
            target_type: HirType,
            source: str,
            elem_metadata: CallableStorageMetadata,
        ) -> None: ...

        def _emit_list_index_loop_prologue(
            self,
            list_var: MirVar,
            int64_type: HirPrimitiveType,
        ) -> tuple[MirVar, MirVar]: ...

        def _emit_list_index_loop_condition(
            self,
            cond_block: MirBasicBlock,
            body_block: MirBasicBlock,
            merge_block: MirBasicBlock,
            idx_alloc: MirVar,
            len_var: MirVar,
            int64_type: HirPrimitiveType,
        ) -> MirVar: ...

        def _emit_list_index_loop_body(
            self,
            stmt: HirFor,
            body_block: MirBasicBlock,
            step_block: MirBasicBlock,
            list_type: HirListType,
            list_var: MirVar,
            target_specs: list[tuple[str, HirType, str]],
            state: _ListIndexLoopState,
            idx_val: MirVar,
        ) -> None: ...

        def _new_list_index_value(
            self,
            name: str,
            typ: HirType,
            state: _ListIndexLoopState,
        ) -> MirVar: ...

        def _apply_list_index_element_metadata(
            self,
            value: MirVar,
            typ: HirType,
            metadata: CallableStorageMetadata,
        ) -> None: ...

        def _list_index_element_metadata(
            self,
            state: _ListIndexLoopState,
            elem_type: HirType,
            idx_val: MirVar,
        ) -> dict[str, object]: ...

        def _emit_list_index_loop_step(
            self,
            step_block: MirBasicBlock,
            cond_block: MirBasicBlock,
            idx_alloc: MirVar,
            int64_type: HirPrimitiveType,
        ) -> None: ...

else:

    class _ListIndexLoopHost:
        """Static host placeholder not instantiated at runtime."""


class ListIndexLoopLoweringMixin:
    """Lower list iteration to index loops over the list runtime."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # parameter name matching property setter contract

    def _lower_for_list(
        self: _ListIndexLoopHost, stmt: HirFor, list_type: HirListType
    ) -> None:
        """Lower `for x in list[T]` to an index loop over the list runtime."""
        list_var, _ = self._lower_expr(stmt.iterable)
        self._lower_list_index_loop(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract
            stmt,
            list_type,
            list_var,
            self._loop_value_target_specs(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract
                stmt.targets,
                list_type.inner,
                "for over list expects one target or tuple-arity targets",
            ),
        )

    def _lower_for_enumerate_list(
        self: _ListIndexLoopHost, stmt: HirFor, list_type: HirListType
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(list) expects two targets")
        enumerate_call = cast(HirCall, stmt.iterable)
        list_var, _ = self._lower_expr(enumerate_call.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_list_index_loop(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract
            stmt,
            list_type,
            list_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], list_type.inner, "value"),
            ],
        )

    def _lower_list_index_loop(
        self: _ListIndexLoopHost,
        stmt: HirFor,
        list_type: HirListType,
        list_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        list_callable_storage_abi = list_var.callable_storage_abi
        state = self._prepare_list_index_loop_state(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract
            list_var, target_specs, list_callable_storage_abi
        )
        len_var, idx_alloc = self._emit_list_index_loop_prologue(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract
            list_var, int64_type
        )

        cond_block = mf.new_block("for_list_cond")
        body_block = mf.new_block("for_list_body")
        step_block = mf.new_block("for_list_step")
        merge_block = mf.new_block("for_list_merge")
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract

        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        idx_val = self._emit_list_index_loop_condition(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract
            cond_block, body_block, merge_block, idx_alloc, len_var, int64_type
        )
        self._emit_list_index_loop_body(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract
            stmt,
            body_block,
            step_block,
            list_type,
            list_var,
            target_specs,
            state,
            idx_val,
        )
        self._emit_list_index_loop_step(step_block, cond_block, idx_alloc, int64_type)  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract

        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract
        _ = self._loop_stack.pop()  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract
        for target_name, old_binding in reversed(state.old_bindings):
            self._restore_loop_target(target_name, old_binding)  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract

    def _prepare_list_index_loop_state(
        self: _ListIndexLoopHost,
        list_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
        list_callable_storage_abi: CallableStorageAbi | None,
    ) -> _ListIndexLoopState:
        """Bind loop targets while preserving list element callable ABI projection."""

        elem_callable_storage_abi = self._list_element_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment invokes shared lowering via narrow host contract
            list_var, list_callable_storage_abi
        )
        elem_metadata = cast(
            CallableStorageMetadata,
            cast(object, self._project_list_element_callable_metadata(
                list_var, list_callable_storage_abi
            )),
        )
        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, source in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            self._apply_list_index_target_metadata(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
                alloc, target_type, source, elem_metadata
            )
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        return _ListIndexLoopState(
            old_bindings=old_bindings,
            target_allocs=target_allocs,
            list_callable_storage_abi=list_callable_storage_abi,
            elem_callable_storage_abi=elem_callable_storage_abi,
            elem_metadata=elem_metadata,
        )

    def _apply_list_index_target_metadata(
        self: _ListIndexLoopHost,
        alloc: MirVar,
        target_type: HirType,
        source: str,
        elem_metadata: CallableStorageMetadata,
    ) -> None:
        if source != "value":
            return
        canonical_type = self._canonical_type(target_type)
        if (
            elem_metadata.get("elem_callable_abi") == "clean"
            and isinstance(canonical_type, HirFuncType)
        ):
            alloc.callable_abi = "clean"
        if (
            elem_metadata.get("elem_list_elem_callable_abi") == "clean"
            and isinstance(canonical_type, HirListType)
        ):
            self._apply_list_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
                alloc, target_type, elem_list_elem_callable_abi="clean"
            )
        ref_inner_callable_abi = elem_metadata.get("elem_ref_inner_callable_abi")
        if ref_inner_callable_abi is not None:
            self._apply_list_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
                alloc,
                target_type,
                elem_ref_inner_callable_abi=ref_inner_callable_abi,
            )
        tuple_callable_abis = elem_metadata.get("elem_tuple_elem_callable_abis")
        if tuple_callable_abis is not None and isinstance(canonical_type, HirTupleType):
            alloc.tuple_elem_callable_abis = tuple_callable_abis
        if isinstance(canonical_type, HirDictType):
            alloc.dict_value_callable_abi = elem_metadata.get(
                "elem_dict_value_callable_abi"
            )
            alloc.dict_value_list_elem_callable_abi = elem_metadata.get(
                "elem_dict_value_list_elem_callable_abi"
            )
            alloc.dict_value_tuple_elem_callable_abis = elem_metadata.get(
                "elem_dict_value_tuple_elem_callable_abis"
            )

    def _emit_list_index_loop_prologue(
        self: _ListIndexLoopHost,
        list_var: MirVar,
        int64_type: HirPrimitiveType,
    ) -> tuple[MirVar, MirVar]:
        """Emit initialization instructions for list length and index storage."""

        len_var = self._current_func.new_var("list_len")
        len_var.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            MirInstr(
                opcode=Opcode.LIST_LEN,
                dest=len_var,
                lhs=MirOperand(kind="var", value=list_var),
            )
        )
        idx_alloc = self._current_func.new_var("list_idx_addr")
        idx_alloc.type = int64_type
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc))  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
        zero = self._zero_value(self._current_func, int64_type)  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        return len_var, idx_alloc

    def _emit_list_index_loop_condition(
        self: _ListIndexLoopHost,
        cond_block: MirBasicBlock,
        body_block: MirBasicBlock,
        merge_block: MirBasicBlock,
        idx_alloc: MirVar,
        len_var: MirVar,
        int64_type: HirPrimitiveType,
    ) -> MirVar:
        """Emit the condition block for the list index loop and return the current index."""

        self._current_block = cond_block  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
        idx_val = self._current_func.new_var("list_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            MirInstr(opcode=Opcode.LOAD, dest=idx_val, lhs=MirOperand(kind="var", value=idx_alloc))
        )
        cond_val = self._current_func.new_var("list_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=cond_val,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(kind="var", value=len_var),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_val),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )
        return idx_val

    def _emit_list_index_loop_body(
        self: _ListIndexLoopHost,
        stmt: HirFor,
        body_block: MirBasicBlock,
        step_block: MirBasicBlock,
        list_type: HirListType,
        list_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
        state: _ListIndexLoopState,
        idx_val: MirVar,
    ) -> None:
        """Emit list element load, target store, and user loop body."""

        self._current_block = body_block  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
        for target_name, _, source in target_specs:
            if source == "index":
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=idx_val),
                        rhs=MirOperand(kind="var", value=state.target_allocs[target_name]),
                    )
                )
        elem_addr = self._new_list_index_value("list_iter_elem", list_type.inner, state)  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            MirInstr(
                opcode=Opcode.LIST_GET_ADDR,
                dest=elem_addr,
                lhs=MirOperand(kind="var", value=list_var),
                rhs=MirOperand(
                    kind="const",
                    value=self._list_index_element_metadata(state, list_type.inner, idx_val),  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
                ),
            )
        )
        elem_val = self._new_list_index_value("list_iter_value", list_type.inner, state)  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=elem_val,
                lhs=MirOperand(kind="var", value=elem_addr),
            )
        )
        self._store_loop_value_targets(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            target_specs, state.target_allocs, elem_val, list_type.inner
        )
        self._enter_scope()
        for statement in stmt.body:
            self._lower_stmt(statement)
        self._leave_scope()
        if self._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

    def _new_list_index_value(
        self: _ListIndexLoopHost,
        name: str,
        typ: HirType,
        state: _ListIndexLoopState,
    ) -> MirVar:
        value = self._current_func.new_var(name)
        value.type = typ
        value.callable_storage_abi = state.elem_callable_storage_abi
        self._apply_list_index_element_metadata(value, typ, state.elem_metadata)  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
        return value

    def _apply_list_index_element_metadata(
        self: _ListIndexLoopHost,
        value: MirVar,
        typ: HirType,
        metadata: CallableStorageMetadata,
    ) -> None:
        self._apply_list_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            value,
            typ,
            elem_callable_abi=metadata.get("elem_callable_abi"),
            elem_list_elem_callable_abi=metadata.get("elem_list_elem_callable_abi"),
            elem_tuple_elem_callable_abis=metadata.get("elem_tuple_elem_callable_abis"),
            elem_tuple_elem_list_elem_callable_abis=metadata.get(
                "elem_tuple_elem_list_elem_callable_abis"
            ),
            elem_tuple_elem_tuple_elem_callable_abis=metadata.get(
                "elem_tuple_elem_tuple_elem_callable_abis"
            ),
            elem_tuple_elem_dict_value_callable_abis=metadata.get(
                "elem_tuple_elem_dict_value_callable_abis"
            ),
            elem_dict_value_callable_abi=metadata.get("elem_dict_value_callable_abi"),
            elem_dict_value_list_elem_callable_abi=metadata.get(
                "elem_dict_value_list_elem_callable_abi"
            ),
            elem_dict_value_tuple_elem_callable_abis=metadata.get(
                "elem_dict_value_tuple_elem_callable_abis"
            ),
            elem_dict_value_tuple_elem_list_elem_callable_abis=metadata.get(
                "elem_dict_value_tuple_elem_list_elem_callable_abis"
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=metadata.get(
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=metadata.get(
                "elem_dict_value_tuple_elem_dict_value_callable_abis"
            ),
            elem_ref_inner_callable_abi=metadata.get("elem_ref_inner_callable_abi"),
        )

    def _list_index_element_metadata(
        self,
        state: _ListIndexLoopState,
        elem_type: HirType,
        idx_val: MirVar,
    ) -> dict[str, object]:
        metadata = state.elem_metadata
        return {
            "elem_type": elem_type,
            "index": idx_val,
            "callable_storage_abi": state.list_callable_storage_abi,
            "elem_callable_abi": metadata.get("elem_callable_abi"),
            "elem_list_elem_callable_abi": metadata.get("elem_list_elem_callable_abi"),
            "elem_tuple_elem_callable_abis": metadata.get("elem_tuple_elem_callable_abis"),
            "elem_tuple_elem_list_elem_callable_abis": metadata.get(
                "elem_tuple_elem_list_elem_callable_abis"
            ),
            "elem_tuple_elem_tuple_elem_callable_abis": metadata.get(
                "elem_tuple_elem_tuple_elem_callable_abis"
            ),
            "elem_tuple_elem_dict_value_callable_abis": metadata.get(
                "elem_tuple_elem_dict_value_callable_abis"
            ),
            "elem_dict_value_callable_abi": metadata.get("elem_dict_value_callable_abi"),
            "elem_dict_value_list_elem_callable_abi": metadata.get(
                "elem_dict_value_list_elem_callable_abi"
            ),
            "elem_dict_value_tuple_elem_callable_abis": metadata.get(
                "elem_dict_value_tuple_elem_callable_abis"
            ),
            "elem_dict_value_tuple_elem_list_elem_callable_abis": metadata.get(
                "elem_dict_value_tuple_elem_list_elem_callable_abis"
            ),
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis": metadata.get(
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
            ),
            "elem_dict_value_tuple_elem_dict_value_callable_abis": metadata.get(
                "elem_dict_value_tuple_elem_dict_value_callable_abis"
            ),
            "elem_ref_inner_callable_abi": metadata.get("elem_ref_inner_callable_abi"),
        }

    def _emit_list_index_loop_step(
        self: _ListIndexLoopHost,
        step_block: MirBasicBlock,
        cond_block: MirBasicBlock,
        idx_alloc: MirVar,
        int64_type: HirPrimitiveType,
    ) -> None:
        """Emit index increment and back-edge branch to the condition block."""

        self._current_block = step_block  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
        step_idx = self._current_func.new_var("list_idx")
        step_idx.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            MirInstr(opcode=Opcode.LOAD, dest=step_idx, lhs=MirOperand(kind="var", value=idx_alloc))
        )
        one = self._current_func.new_var("one")
        one.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            MirInstr(
                opcode=Opcode.ADD,
                dest=one,
                lhs=MirOperand(kind="const", value=1, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            )
        )
        next_idx = self._current_func.new_var("list_next_idx")
        next_idx.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            MirInstr(
                opcode=Opcode.ADD,
                dest=next_idx,
                lhs=MirOperand(kind="var", value=step_idx),
                rhs=MirOperand(kind="var", value=one),
            )
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=next_idx),
                rhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # list index loop fragment calls shared lowering helpers via narrow host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )
