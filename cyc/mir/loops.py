"""MIR lowering helpers for for-loop forms."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirDictType,
    HirFor,
    HirFunction,
    HirFuncType,
    HirListType,
    HirNameRef,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
)
from cyc.mir.array_iterator_loops import ArrayIteratorLoopLoweringMixin
from cyc.mir.cleanup_contract import CleanupLoopInfo, CleanupLoweringContext
from cyc.mir.dict_view_iterator_loops import DictViewIteratorLoweringMixin
from cyc.mir.hash_iterator_loops import HashIteratorLoopLoweringMixin
from cyc.mir.hash_loops import HashLoopLoweringMixin
from cyc.mir.index_loops import IndexLoopLoweringMixin
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.iterator_loops import IteratorLoopLoweringMixin
from cyc.mir.iterator_state import IteratorStateLoweringMixin
from cyc.mir.list_iterator_loops import ListIteratorLoopLoweringMixin
from cyc.mir.range_loops import RangeLoopLoweringMixin
from cyc.mir.sequence_loops import SequenceLoopLoweringMixin
from cyc.mir.tuple_iterator_loops import TupleIteratorLoweringMixin

if TYPE_CHECKING:
    from cyc.mir.lower_host import LoweringHost

__all__: list[str] = [
    "LoopLoweringHost",
    "LoopLoweringMixin",
    "LoopLoweringOrchestrator",
]


if TYPE_CHECKING:

    class _LoopHost(LoweringHost, Protocol):
        """Declare host capabilities consumed by the loop composition fragment."""

        _current_func: MirFunction
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        _loop_stack: list[CleanupLoopInfo]
        _for_target_decl_stack: list[dict[str, HirVarDecl]] | None

        def _module_global_for_decl(self, declaration: HirVarDecl) -> MirVar | None: ...

        def _lower_for_range(self, stmt: HirFor) -> None: ...
        def _lower_for_enumerate_list(self, stmt: HirFor, list_type: HirListType) -> None: ...
        def _lower_for_enumerate_list_iterator(
            self, stmt: HirFor, iterator_type: HirType
        ) -> None: ...
        def _lower_for_enumerate_array_iterator(
            self, stmt: HirFor, iterator_type: HirType
        ) -> None: ...
        def _lower_for_enumerate_hash_iterator(
            self, stmt: HirFor, iterator_type: HirType
        ) -> None: ...
        def _lower_for_enumerate_dict_view_iterator(
            self, stmt: HirFor, iterator_type: HirType
        ) -> None: ...
        def _lower_for_enumerate_array(self, stmt: HirFor, array_type: HirArrayType) -> None: ...
        def _lower_for_enumerate_tuple(self, stmt: HirFor, tuple_type: HirTupleType) -> None: ...
        def _lower_for_enumerate_tuple_iterator(
            self, stmt: HirFor, iterator_type: HirType
        ) -> None: ...
        def _lower_for_enumerate_dict(self, stmt: HirFor, dict_type: HirDictType) -> None: ...
        def _lower_for_enumerate_dict_view(self, stmt: HirFor, view_type: HirType) -> None: ...
        def _lower_for_enumerate_set(self, stmt: HirFor, set_type: HirSetType) -> None: ...
        def _lower_for_enumerate_sequence_protocol(
            self, stmt: HirFor, source_type: HirType
        ) -> None: ...
        def _lower_for_enumerate_iterator_protocol(
            self, stmt: HirFor, source_type: HirType
        ) -> None: ...
        def _lower_for_list(self, stmt: HirFor, list_type: HirListType) -> None: ...
        def _lower_for_list_iterator(self, stmt: HirFor, iterator_type: HirType) -> None: ...
        def _lower_for_array_iterator(self, stmt: HirFor, iterator_type: HirType) -> None: ...
        def _lower_for_hash_iterator(self, stmt: HirFor, iterator_type: HirType) -> None: ...
        def _lower_for_dict_view_iterator(self, stmt: HirFor, iterator_type: HirType) -> None: ...
        def _lower_for_dict(self, stmt: HirFor, dict_type: HirDictType) -> None: ...
        def _lower_for_dict_view(self, stmt: HirFor, view_type: HirType) -> None: ...
        def _lower_for_set(self, stmt: HirFor, set_type: HirSetType) -> None: ...
        def _lower_for_array(self, stmt: HirFor, array_type: HirArrayType) -> None: ...
        def _lower_for_tuple(self, stmt: HirFor, tuple_type: HirTupleType) -> None: ...
        def _lower_for_tuple_iterator(self, stmt: HirFor, iterator_type: HirType) -> None: ...
        def _lower_for_sequence_protocol(self, stmt: HirFor, source_type: HirType) -> None: ...
        def _lower_for_iterator_protocol(self, stmt: HirFor, source_type: HirType) -> None: ...
        def _lower_for_general(self, stmt: HirFor) -> None: ...
        def _enumerate_source_type(self, stmt: HirFor) -> HirType | None: ...
        def _is_range_for(self, stmt: HirFor) -> bool: ...
        def _lower_for_enumerate(self, stmt: HirFor, source_type: HirType) -> None: ...
        def _lower_for_iterable(self, stmt: HirFor, iterable_type: HirType) -> None: ...
        def _has_sequence_protocol_lowering(self, stmt: HirFor) -> bool: ...
        def _has_iterator_protocol_lowering(self, stmt: HirFor) -> bool: ...
        def _is_list_iterator_type(self, typ: HirType | None) -> bool: ...
        def _is_array_iterator_type(self, typ: HirType | None) -> bool: ...
        def _is_hash_iterator_type(self, typ: HirType | None) -> bool: ...
        def _is_dict_view_iterator_type(self, typ: HirType | None) -> bool: ...
        def _is_tuple_iterator_type(self, typ: HirType | None) -> bool: ...
        def _is_dict_view_type(self, typ: HirType | None) -> bool: ...
        def _tuple_elem_addr(
            self, tuple_ptr: MirVar, elem_type: HirType, index: int, name: str
        ) -> MirVar: ...
        def _mark_owned_loop_value(
            self, var: MirVar, value_type: HirType
        ) -> None: ...

else:

    class _LoopHost:
        """Empty runtime base class; replaced by the loop contract during static checking."""


LoopLoweringHost = _LoopHost


@dataclass(slots=True)
class LoopLoweringOrchestrator:
    """Own the for-loop entry point and keep concrete iterable lowering in loop fragments."""

    host: LoopLoweringHost

    def lower_for(self, stmt: HirFor) -> None:
        """Lower a for-loop while preserving cleanup semantics for each iterable branch."""

        LoopLoweringMixin._lower_for(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # narrow host contract compatible with loop mixin
            self.host, stmt
        )


class LoopLoweringMixin(
    HashLoopLoweringMixin,
    HashIteratorLoopLoweringMixin,
    IndexLoopLoweringMixin,
    ArrayIteratorLoopLoweringMixin,
    IteratorStateLoweringMixin,
    IteratorLoopLoweringMixin,
    ListIteratorLoopLoweringMixin,
    DictViewIteratorLoweringMixin,
    TupleIteratorLoweringMixin,
    RangeLoopLoweringMixin,
    SequenceLoopLoweringMixin,
):
    """Lower range and built-in iterable for-loops to MIR control flow."""

    if TYPE_CHECKING:
        @property
        def _for_depth(self) -> int: ...
        @_for_depth.setter
        def _for_depth(self, _value: int) -> None: ...

    _for_target_decl_stack: list[dict[str, HirVarDecl]] | None = None

    def _lower_for(self: _LoopHost, stmt: HirFor) -> None:
        """Lower for loop. Uses range intrinsic or iterator protocol."""
        target_decl_stack = self._for_target_decl_stack  # pyright: ignore[reportPrivateUsage]  # narrow loop fragment stack state
        if target_decl_stack is None:
            target_decl_stack = []
            self._for_target_decl_stack = target_decl_stack  # pyright: ignore[reportPrivateUsage]  # narrow loop fragment stack state
        target_decl_stack.append(
            {decl.name: decl for decl in stmt.target_declarations}
        )
        self._for_depth += 1
        try:
            enumerate_source_type = self._enumerate_source_type(stmt)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering capabilities via host contract
            iterable_type = self._canonical_type(stmt.iterable.resolved_type)

            if self._is_range_for(stmt):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
                self._lower_for_range(stmt)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            elif enumerate_source_type is not None:
                self._lower_for_enumerate(stmt, enumerate_source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            elif iterable_type is None:
                self._lower_for_general(stmt)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            else:
                self._lower_for_iterable(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        finally:
            self._for_depth -= 1
            _ = target_decl_stack.pop()

    def _is_range_for(self: _LoopHost, stmt: HirFor) -> bool:
        return (
            isinstance(stmt.iterable, HirCall)
            and isinstance(stmt.iterable.callee, HirNameRef)
            and stmt.iterable.callee.name == "range"
            and len(stmt.iterable.args) >= 1
        )

    def _has_sequence_protocol_lowering(self: _LoopHost, stmt: HirFor) -> bool:
        return isinstance(
            stmt.loop_dispatch.sequence_len_function, HirFunction
        ) and isinstance(
            stmt.loop_dispatch.sequence_getitem_function,
            HirFunction,
        )

    def _has_iterator_protocol_lowering(self: _LoopHost, stmt: HirFor) -> bool:
        return isinstance(
            stmt.loop_dispatch.iterator_iter_function, HirFunction
        ) and isinstance(stmt.loop_dispatch.iterator_next_function, HirFunction)

    def _lower_for_enumerate(
        self: _LoopHost, stmt: HirFor, source_type: HirType
    ) -> None:
        if isinstance(source_type, HirListType):
            self._lower_for_enumerate_list(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._is_list_iterator_type(source_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_enumerate_list_iterator(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._is_array_iterator_type(source_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_enumerate_array_iterator(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._is_hash_iterator_type(source_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_enumerate_hash_iterator(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._is_dict_view_iterator_type(source_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_enumerate_dict_view_iterator(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif isinstance(source_type, HirArrayType):
            self._lower_for_enumerate_array(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif isinstance(source_type, HirTupleType):
            self._lower_for_enumerate_tuple(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._is_tuple_iterator_type(source_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_enumerate_tuple_iterator(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif isinstance(source_type, HirDictType):
            self._lower_for_enumerate_dict(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._is_dict_view_type(source_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_enumerate_dict_view(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif isinstance(source_type, HirSetType):
            self._lower_for_enumerate_set(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._has_sequence_protocol_lowering(stmt):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_enumerate_sequence_protocol(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._has_iterator_protocol_lowering(stmt):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_enumerate_iterator_protocol(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        else:
            self._lower_for_general(stmt)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract

    def _lower_for_iterable(
        self: _LoopHost, stmt: HirFor, iterable_type: HirType
    ) -> None:
        if isinstance(iterable_type, HirListType):
            self._lower_for_list(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._is_list_iterator_type(iterable_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_list_iterator(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._is_array_iterator_type(iterable_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_array_iterator(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._is_hash_iterator_type(iterable_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_hash_iterator(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._is_dict_view_iterator_type(iterable_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_dict_view_iterator(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif isinstance(iterable_type, HirDictType):
            self._lower_for_dict(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif self._is_dict_view_type(iterable_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
            self._lower_for_dict_view(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif isinstance(iterable_type, HirSetType):
            self._lower_for_set(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering via host contract
        elif isinstance(iterable_type, HirArrayType):
            self._lower_for_array(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
        elif isinstance(iterable_type, HirTupleType):
            self._lower_for_tuple(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
        elif self._is_tuple_iterator_type(iterable_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
            self._lower_for_tuple_iterator(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
        elif self._has_sequence_protocol_lowering(stmt):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
            self._lower_for_sequence_protocol(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
        elif self._has_iterator_protocol_lowering(stmt):  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
            self._lower_for_iterator_protocol(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
        else:
            self._lower_for_general(stmt)  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract

    def _bind_loop_target(
        self: _LoopHost,
        name: str,
        typ: HirType | None = None,
    ) -> tuple[MirVar | None, MirVar]:
        """Bind or reuse the function-scoped for-loop target slot, allocating a new local slot in the function entry block."""
        target_decl_stack = self._for_target_decl_stack  # pyright: ignore[reportPrivateUsage]  # narrow loop fragment stack state
        target_decl = (
            target_decl_stack[-1].get(name) if target_decl_stack else None
        )
        if (
            isinstance(target_decl, HirVarDecl)
            and target_decl.is_redefinition
            and isinstance(target_decl.redefined_target, HirVarDecl)
            and target_decl.redefined_target.is_global
        ):
            global_alloc = self._module_global_for_decl(  # pyright: ignore[reportPrivateUsage]  # narrow loop fragment accesses module global slot
                target_decl.redefined_target
            )
            if global_alloc is not None:
                return self._var_map.get(name), global_alloc
        existing = self._var_map.get(name)
        if existing is not None:
            if existing.type is None and typ is not None:
                existing.type = typ
            return existing, existing
        function = self._current_func  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
        alloc = MirVar(name=f"%{name}_addr", type=typ)
        used_names = {local.name for local in (*function.params, *function.locals)}
        if alloc.name in used_names:
            base_name = alloc.name
            suffix = len(function.locals)
            while alloc.name in used_names:
                alloc.name = f"{base_name}__cy_scope{suffix}"
                suffix += 1
        function.locals.append(alloc)
        entry = function.entry_block or self._current_block  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
        insert_at = 0
        while insert_at < len(entry.instructions):
            instruction = entry.instructions[insert_at]
            if not isinstance(instruction, MirInstr) or instruction.opcode != Opcode.ALLOCA:
                break
            insert_at += 1
        entry.instructions.insert(insert_at, MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        self._var_map[name] = alloc
        return None, alloc

    def _restore_loop_target(
        self: _LoopHost, name: str, old_binding: MirVar | None
    ) -> None:
        """Keep the function-scoped for-loop target bound after loop exit without reverting."""
        _ = (name, old_binding)

    def _loop_value_target_specs(
        self: _LoopHost,
        targets: list[str],
        value_type: HirType,
        error_message: str,
    ) -> list[tuple[str, HirType, str]]:
        value_type = self._canonical_type(value_type)
        if len(targets) == 1:
            return [(targets[0], value_type, "value")]
        if not isinstance(value_type, HirTupleType) or len(targets) != len(
            value_type.elements
        ):
            raise TypeError(error_message)
        return [
            (target, element_type, f"tuple_item:{index}")
            for index, (target, element_type) in enumerate(
                zip(targets, value_type.elements)
            )
        ]

    def _store_loop_value_targets(
        self: _LoopHost,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
        value_var: MirVar,
        value_type: HirType,
        *,
        rearm_owned_targets: bool = False,
        rearm_owned_target_names: set[str] | None = None,
    ) -> None:
        tuple_ptr = None
        value_type = self._canonical_type(value_type)
        cleanup_host = cast(CleanupLoweringContext, cast(object, self))
        for target_name, _, source in target_specs:
            target_alloc = target_allocs[target_name]
            is_value_target = source == "value" or source.startswith("tuple_item:")
            rearm_this_target = rearm_owned_targets and (
                rearm_owned_target_names is None
                or target_name in rearm_owned_target_names
            )
            if is_value_target and rearm_this_target:
                _ = cleanup_host._emit_registered_cleanup_before_store(  # pyright: ignore[reportPrivateUsage]  # release old object before overwriting owned loop target
                    target_name
                )
            elif (
                is_value_target
                and cleanup_host._dynamic_cleanup_stack is not None  # pyright: ignore[reportPrivateUsage]  # release old object before overwriting existing ownership slot
            ):
                slot_var = cleanup_host._dynamic_slot_vars.get(target_alloc.name)  # pyright: ignore[reportPrivateUsage]  # release old object before overwriting existing ownership slot
                if slot_var is not None:
                    cleanup_host._emit_dynamic_cleanup_destroy_slot(  # pyright: ignore[reportPrivateUsage]  # release old object before overwriting existing ownership slot
                        slot_var, active_unwind=False
                    )
            if source == "value":
                if rearm_this_target:
                    self._mark_owned_loop_value(value_var, value_type)  # pyright: ignore[reportPrivateUsage]  # transfer ownership from iterator out-slot without extra copy
                self._copy_callable_storage_abi(target_alloc, value_var)
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=value_var),
                        rhs=MirOperand(kind="var", value=target_alloc),
                    )
                )
                if rearm_this_target:
                    cleanup_host._mark_cleanup_owner_reinitialized(  # pyright: ignore[reportPrivateUsage]  # activate cleanup for newly stored loop target
                        target_name
                    )
                continue
            if not source.startswith("tuple_item:"):
                continue
            if not isinstance(value_type, HirTupleType):
                raise TypeError(
                    f"Cannot unpack loop value of non-tuple type {value_type}"
                )
            if tuple_ptr is None:
                if rearm_owned_targets:
                    self._mark_owned_loop_value(value_var, value_type)  # pyright: ignore[reportPrivateUsage]  # move tuple from iterator out-slot into unpack slot without extra copy
                tuple_ptr = self._current_func.new_var("loop_tuple_value_addr")  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
                tuple_ptr.type = value_type
                self._copy_callable_storage_abi(tuple_ptr, value_var)
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
                    MirInstr(opcode=Opcode.ALLOCA, dest=tuple_ptr)
                )
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=value_var),
                        rhs=MirOperand(kind="var", value=tuple_ptr),
                    )
                )
            index = int(source.split(":", 1)[1])
            element_type = value_type.elements[index]
            elem_addr = self._tuple_elem_addr(  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
                tuple_ptr, element_type, index, "loop_tuple_elem_addr"
            )
            elem_var = self._current_func.new_var("loop_tuple_elem")  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
            elem_var.type = element_type
            self._copy_callable_storage_abi(elem_var, elem_addr)
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=elem_var,
                    lhs=MirOperand(kind="var", value=elem_addr),
                )
            )
            if rearm_this_target:
                self._mark_owned_loop_value(elem_var, element_type)  # pyright: ignore[reportPrivateUsage]  # transfer ownership of unpacked element into target slot
            self._copy_callable_storage_abi(target_allocs[target_name], elem_var)
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # loop fragment calls shared lowering helpers via host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=elem_var),
                    rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                )
            )
            if rearm_this_target:
                cleanup_host._mark_cleanup_owner_reinitialized(  # pyright: ignore[reportPrivateUsage]  # activate cleanup for newly stored unpacked loop target
                    target_name
                )

    def _mark_owned_loop_value(
        self: _LoopHost,
        var: MirVar,
        value_type: HirType,
    ) -> None:
        canonical = self._canonical_type(value_type)
        if isinstance(canonical, HirFuncType):
            var.mark_callable_environment_owned(True)
        elif isinstance(canonical, HirListType):
            var.mark_cleanup_resource_owned("list")
        elif isinstance(canonical, HirDictType):
            var.mark_cleanup_resource_owned("dict")
        elif isinstance(canonical, HirSetType):
            var.mark_cleanup_resource_owned("set")
        elif isinstance(canonical, HirTupleType):
            var.mark_tuple_environment_owned(True)
        elif isinstance(canonical, HirArrayType):
            var.mark_cleanup_resource_owned("array")
        elif isinstance(canonical, HirVariantType):
            var.mark_cleanup_resource_owned("variant")
        elif isinstance(canonical, HirUnresolvedType):
            var.mark_cleanup_resource_owned("class")

    def _enumerate_source_type(self: _LoopHost, stmt: HirFor) -> HirType | None:
        if not (
            isinstance(stmt.iterable, HirCall)
            and isinstance(stmt.iterable.callee, HirNameRef)
            and stmt.iterable.callee.name == "enumerate"
            and len(stmt.iterable.args) == 1
            and not stmt.iterable.kwargs
        ):
            return None
        return self._canonical_type(stmt.iterable.args[0].resolved_type)

    def _lower_for_general(self: _LoopHost, _stmt: HirFor) -> None:
        raise TypeError(
            "for currently supports range, list, array, tuple, dict, set, "
            + "dict views, sequence protocol objects, and iterator protocol objects"
        )
