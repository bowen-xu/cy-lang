"""MIR lowering helpers for for-loop forms."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, override

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirDictType,
    HirFor,
    HirFunction,
    HirListType,
    HirNameRef,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.mir.array_iterator_loops import ArrayIteratorLoopLoweringMixin
from cyc.mir.cleanup_contract import CleanupLoopInfo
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
        """声明 loop composition fragment 消费的宿主能力。"""

        _current_func: MirFunction
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        @property
        def _var_map(self) -> dict[str, MirVar]: ...
        @_var_map.setter
        def _var_map(self, value: dict[str, MirVar]) -> None: ...
        _loop_stack: list[CleanupLoopInfo]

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

else:

    class _LoopHost:
        """运行时空基类；静态检查阶段由 loop contract 替代。"""


LoopLoweringHost = _LoopHost


@dataclass(slots=True)
class LoopLoweringOrchestrator:
    """拥有 for-loop 入口，并把具体 iterable lowering 留在 loop fragments。"""

    host: LoopLoweringHost

    def lower_for(self, stmt: HirFor) -> None:
        """降低 for 循环并保留各 iterable 分支的 cleanup 语义。"""

        LoopLoweringMixin._lower_for(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # 兼容 loop mixin 的窄 host contract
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

    def _lower_for(self: _LoopHost, stmt: HirFor) -> None:
        """Lower for loop. Uses range intrinsic or iterator protocol."""
        self._for_depth += 1
        try:
            enumerate_source_type = self._enumerate_source_type(stmt)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            iterable_type = self._canonical_type(stmt.iterable.resolved_type)

            if self._is_range_for(stmt):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
                self._lower_for_range(stmt)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            elif enumerate_source_type is not None:
                self._lower_for_enumerate(stmt, enumerate_source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            elif iterable_type is None:
                self._lower_for_general(stmt)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            else:
                self._lower_for_iterable(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        finally:
            self._for_depth -= 1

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
            self._lower_for_enumerate_list(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._is_list_iterator_type(source_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_enumerate_list_iterator(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._is_array_iterator_type(source_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_enumerate_array_iterator(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._is_hash_iterator_type(source_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_enumerate_hash_iterator(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._is_dict_view_iterator_type(source_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_enumerate_dict_view_iterator(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif isinstance(source_type, HirArrayType):
            self._lower_for_enumerate_array(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif isinstance(source_type, HirTupleType):
            self._lower_for_enumerate_tuple(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._is_tuple_iterator_type(source_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_enumerate_tuple_iterator(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif isinstance(source_type, HirDictType):
            self._lower_for_enumerate_dict(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._is_dict_view_type(source_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_enumerate_dict_view(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif isinstance(source_type, HirSetType):
            self._lower_for_enumerate_set(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._has_sequence_protocol_lowering(stmt):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_enumerate_sequence_protocol(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._has_iterator_protocol_lowering(stmt):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_enumerate_iterator_protocol(stmt, source_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        else:
            self._lower_for_general(stmt)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力

    def _lower_for_iterable(
        self: _LoopHost, stmt: HirFor, iterable_type: HirType
    ) -> None:
        if isinstance(iterable_type, HirListType):
            self._lower_for_list(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._is_list_iterator_type(iterable_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_list_iterator(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._is_array_iterator_type(iterable_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_array_iterator(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._is_hash_iterator_type(iterable_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_hash_iterator(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._is_dict_view_iterator_type(iterable_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_dict_view_iterator(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif isinstance(iterable_type, HirDictType):
            self._lower_for_dict(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._is_dict_view_type(iterable_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_dict_view(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif isinstance(iterable_type, HirSetType):
            self._lower_for_set(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif isinstance(iterable_type, HirArrayType):
            self._lower_for_array(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif isinstance(iterable_type, HirTupleType):
            self._lower_for_tuple(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._is_tuple_iterator_type(iterable_type):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_tuple_iterator(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._has_sequence_protocol_lowering(stmt):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_sequence_protocol(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        elif self._has_iterator_protocol_lowering(stmt):  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            self._lower_for_iterator_protocol(stmt, iterable_type)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        else:
            self._lower_for_general(stmt)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力

    def _bind_loop_target(
        self: _LoopHost,
        name: str,
        typ: HirType | None = None,
    ) -> tuple[MirVar | None, MirVar]:
        """Create a stack slot for a for-loop target and remember any shadowed binding."""
        old_binding = self._var_map.get(name)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        if old_binding is None:
            alloc = MirVar(name=f"%{name}_addr", type=typ)
            self._current_func.locals.append(alloc)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        else:
            alloc = self._current_func.new_var(f"{name}_addr")  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            alloc.type = typ
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc)
        )
        self._var_map[name] = alloc  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        return old_binding, alloc

    def _restore_loop_target(
        self: _LoopHost, name: str, old_binding: MirVar | None
    ) -> None:
        if old_binding is None:
            _ = self._var_map.pop(name, None)  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
        else:
            self._var_map[name] = old_binding  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力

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
    ) -> None:
        tuple_ptr = None
        value_type = self._canonical_type(value_type)
        for target_name, _, source in target_specs:
            if source == "value":
                self._copy_callable_storage_abi(target_allocs[target_name], value_var)
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=value_var),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    )
                )
                continue
            if not source.startswith("tuple_item:"):
                continue
            if not isinstance(value_type, HirTupleType):
                raise TypeError(
                    f"Cannot unpack loop value of non-tuple type {value_type}"
                )
            if tuple_ptr is None:
                tuple_ptr = self._current_func.new_var("loop_tuple_value_addr")  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
                tuple_ptr.type = value_type
                self._copy_callable_storage_abi(tuple_ptr, value_var)
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
                    MirInstr(opcode=Opcode.ALLOCA, dest=tuple_ptr)
                )
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=value_var),
                        rhs=MirOperand(kind="var", value=tuple_ptr),
                    )
                )
            index = int(source.split(":", 1)[1])
            element_type = value_type.elements[index]
            elem_addr = self._tuple_elem_addr(  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
                tuple_ptr, element_type, index, "loop_tuple_elem_addr"
            )
            elem_var = self._current_func.new_var("loop_tuple_elem")  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
            elem_var.type = element_type
            self._copy_callable_storage_abi(elem_var, elem_addr)
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=elem_var,
                    lhs=MirOperand(kind="var", value=elem_addr),
                )
            )
            self._copy_callable_storage_abi(target_allocs[target_name], elem_var)
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # loop fragment 通过宿主契约调用共享 lowering 能力
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=elem_var),
                    rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                )
            )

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
