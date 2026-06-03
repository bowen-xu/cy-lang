"""MIR lowering helpers for for-loop forms."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirDictType,
    HirExpression,
    HirFor,
    HirListType,
    HirNameRef,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.hash_loops import HashLoopLoweringMixin
from cyc.mir.hash_iterator_loops import HashIteratorLoopLoweringMixin
from cyc.mir.index_loops import IndexLoopLoweringMixin
from cyc.mir.array_iterator_loops import ArrayIteratorLoopLoweringMixin
from cyc.mir.iterator_state import IteratorStateLoweringMixin
from cyc.mir.iterator_loops import IteratorLoopLoweringMixin
from cyc.mir.list_iterator_loops import ListIteratorLoopLoweringMixin
from cyc.mir.dict_view_iterator_loops import DictViewIteratorLoweringMixin
from cyc.mir.tuple_iterator_loops import TupleIteratorLoweringMixin
from cyc.mir.range_loops import RangeLoopLoweringMixin
from cyc.mir.sequence_loops import SequenceLoopLoweringMixin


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

    def _lower_for(self, stmt: HirFor):
        """Lower for loop. Uses range intrinsic or iterator protocol."""
        self._for_depth += 1
        try:
            enumerate_source_type = self._enumerate_source_type(stmt)
            iterable_type = self._canonical_type(stmt.iterable.resolved_type)

            if self._is_range_for(stmt):
                self._lower_for_range(stmt)
            elif enumerate_source_type is not None:
                self._lower_for_enumerate(stmt, enumerate_source_type)
            else:
                self._lower_for_iterable(stmt, iterable_type)
        finally:
            self._for_depth -= 1

    def _is_range_for(self, stmt: HirFor) -> bool:
        return (
            isinstance(stmt.iterable, HirCall)
            and isinstance(stmt.iterable.callee, HirNameRef)
            and stmt.iterable.callee.name == 'range'
            and len(stmt.iterable.args) >= 1
        )

    def _has_sequence_protocol_lowering(self, stmt: HirFor) -> bool:
        return (
            getattr(stmt, "_sequence_len_func", None) is not None
            and getattr(stmt, "_sequence_getitem_func", None) is not None
        )

    def _has_iterator_protocol_lowering(self, stmt: HirFor) -> bool:
        return (
            getattr(stmt, "_iterator_iter_func", None) is not None
            and getattr(stmt, "_iterator_next_func", None) is not None
        )

    def _lower_for_enumerate(self, stmt: HirFor, source_type: HirType):
        if isinstance(source_type, HirListType):
            self._lower_for_enumerate_list(stmt, source_type)
        elif self._is_list_iterator_type(source_type):
            self._lower_for_enumerate_list_iterator(stmt, source_type)
        elif self._is_array_iterator_type(source_type):
            self._lower_for_enumerate_array_iterator(stmt, source_type)
        elif self._is_hash_iterator_type(source_type):
            self._lower_for_enumerate_hash_iterator(stmt, source_type)
        elif self._is_dict_view_iterator_type(source_type):
            self._lower_for_enumerate_dict_view_iterator(stmt, source_type)
        elif isinstance(source_type, HirArrayType):
            self._lower_for_enumerate_array(stmt, source_type)
        elif isinstance(source_type, HirTupleType):
            self._lower_for_enumerate_tuple(stmt, source_type)
        elif self._is_tuple_iterator_type(source_type):
            self._lower_for_enumerate_tuple_iterator(stmt, source_type)
        elif isinstance(source_type, HirDictType):
            self._lower_for_enumerate_dict(stmt, source_type)
        elif self._is_dict_view_type(source_type):
            self._lower_for_enumerate_dict_view(stmt, source_type)
        elif isinstance(source_type, HirSetType):
            self._lower_for_enumerate_set(stmt, source_type)
        elif self._has_sequence_protocol_lowering(stmt):
            self._lower_for_enumerate_sequence_protocol(stmt, source_type)
        elif self._has_iterator_protocol_lowering(stmt):
            self._lower_for_enumerate_iterator_protocol(stmt, source_type)
        else:
            self._lower_for_general(stmt)

    def _lower_for_iterable(self, stmt: HirFor, iterable_type: HirType):
        if isinstance(iterable_type, HirListType):
            self._lower_for_list(stmt, iterable_type)
        elif self._is_list_iterator_type(iterable_type):
            self._lower_for_list_iterator(stmt, iterable_type)
        elif self._is_array_iterator_type(iterable_type):
            self._lower_for_array_iterator(stmt, iterable_type)
        elif self._is_hash_iterator_type(iterable_type):
            self._lower_for_hash_iterator(stmt, iterable_type)
        elif self._is_dict_view_iterator_type(iterable_type):
            self._lower_for_dict_view_iterator(stmt, iterable_type)
        elif isinstance(iterable_type, HirDictType):
            self._lower_for_dict(stmt, iterable_type)
        elif self._is_dict_view_type(iterable_type):
            self._lower_for_dict_view(stmt, iterable_type)
        elif isinstance(iterable_type, HirSetType):
            self._lower_for_set(stmt, iterable_type)
        elif isinstance(iterable_type, HirArrayType):
            self._lower_for_array(stmt, iterable_type)
        elif isinstance(iterable_type, HirTupleType):
            self._lower_for_tuple(stmt, iterable_type)
        elif self._is_tuple_iterator_type(iterable_type):
            self._lower_for_tuple_iterator(stmt, iterable_type)
        elif self._has_sequence_protocol_lowering(stmt):
            self._lower_for_sequence_protocol(stmt, iterable_type)
        elif self._has_iterator_protocol_lowering(stmt):
            self._lower_for_iterator_protocol(stmt, iterable_type)
        else:
            self._lower_for_general(stmt)

    def _bind_loop_target(self, name: str, typ=None) -> tuple[MirVar | None, MirVar]:
        """Create a stack slot for a for-loop target and remember any shadowed binding."""
        old_binding = self._var_map.get(name)
        if old_binding is None:
            alloc = MirVar(name=f"%{name}_addr", type=typ)
            self._current_func.locals.append(alloc)
        else:
            alloc = self._current_func.new_var(f"{name}_addr")
            alloc.type = typ
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        self._var_map[name] = alloc
        return old_binding, alloc

    def _restore_loop_target(self, name: str, old_binding: MirVar | None):
        if old_binding is None:
            self._var_map.pop(name, None)
        else:
            self._var_map[name] = old_binding

    def _enumerate_source_type(self, stmt: HirFor):
        if not (
            isinstance(stmt.iterable, HirCall)
            and isinstance(stmt.iterable.callee, HirNameRef)
            and stmt.iterable.callee.name == 'enumerate'
            and len(stmt.iterable.args) == 1
            and not stmt.iterable.kwargs
        ):
            return None
        return self._canonical_type(stmt.iterable.args[0].resolved_type)

    def _lower_for_general(self, stmt: HirFor):
        raise TypeError(
            "for currently supports range, list, array, tuple, dict, set, dict views, sequence protocol objects, "
            "and iterator protocol objects"
        )
