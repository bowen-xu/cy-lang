"""MIR lowering for membership over list values."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, TypedDict, cast, override

from cyc.hir.nodes import (
    HirExpression,
    HirListType,
    HirPrimitiveType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.ir import MirBasicBlock, MirFunction

__all__: list[str] = [
    "ListMembershipLoweringHost",
    "ListMembershipLoweringMixin",
    "ListMembershipLoweringOrchestrator",
    "lower_list_membership",
]


class _ListMembershipBlocks(TypedDict):
    """Control-flow blocks for list membership scan."""

    cond: MirBasicBlock
    body: MirBasicBlock
    found: MirBasicBlock
    step: MirBasicBlock
    merge: MirBasicBlock


if TYPE_CHECKING:

    class ListMembershipLoweringHost(Protocol):
        """Declare lowering capabilities consumed by the list membership fragment."""

        @property
        def _current_func(self) -> MirFunction: ...
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        def _set_current_block(self, block: MirBasicBlock) -> None: ...

        def _lower_expr(
            self, expression: HirExpression
        ) -> tuple[MirVar, HirType | None]: ...

        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...
        def _alloc_zeroed_membership_slot(self, name: str, typ: HirType) -> MirVar: ...
        def _lower_list_membership_len(self, list_var: MirVar) -> MirVar: ...
        def _new_list_membership_blocks(self) -> _ListMembershipBlocks: ...
        def _lower_list_membership_cond(
            self,
            idx_alloc: MirVar,
            len_var: MirVar,
            bool_type: HirPrimitiveType,
            blocks: _ListMembershipBlocks,
        ) -> MirVar: ...
        def _lower_list_membership_body(
            self,
            list_var: MirVar,
            list_type: HirListType,
            idx_val: MirVar,
            needle_var: MirVar,
            bool_type: HirPrimitiveType,
            blocks: _ListMembershipBlocks,
        ) -> None: ...
        def _lower_list_membership_found(
            self,
            result_alloc: MirVar,
            bool_type: HirPrimitiveType,
            blocks: _ListMembershipBlocks,
        ) -> None: ...
        def _lower_list_membership_step(
            self,
            idx_alloc: MirVar,
            cond_label: str,
            blocks: _ListMembershipBlocks,
        ) -> None: ...
        def _load_list_membership_result(
            self, result_alloc: MirVar, bool_type: HirPrimitiveType
        ) -> MirVar: ...

else:

    class ListMembershipLoweringHost:
        """Empty runtime base class; replaced by the lowering contract during static checking."""


_ListMembershipHost = ListMembershipLoweringHost


def lower_list_membership(
    host: ListMembershipLoweringHost,
    list_expr: HirExpression,
    needle_expr: HirExpression,
    list_type: HirListType,
) -> MirVar:
    """Lower list membership via an explicit host."""

    mixin = cast(ListMembershipLoweringMixin, cast(object, host))
    return mixin._lower_list_membership(  # pyright: ignore[reportPrivateUsage]  # compatibility entry point
        list_expr, needle_expr, list_type
    )


class ListMembershipLoweringMixin:
    """Compatibility entry point for list membership lowering."""

    if TYPE_CHECKING:
        @property
        def _current_func(self) -> MirFunction: ...

        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, _value: MirBasicBlock) -> None: ...

        def _set_current_block(self, _block: MirBasicBlock) -> None: ...

        def _zero_value(
            self, _function: object, _value_type: HirType | None
        ) -> MirVar: ...

        def _lower_expr(
            self, _expression: HirExpression
        ) -> tuple[MirVar, HirType | None]: ...

    def _lower_list_membership(
        self: ListMembershipLoweringMixin,
        list_expr: HirExpression,
        needle_expr: HirExpression,
        list_type: HirListType,
    ) -> MirVar:
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        list_var, _ = self._lower_expr(list_expr)
        needle_var, _ = self._lower_expr(needle_expr)
        result_alloc = self._alloc_zeroed_membership_slot(
            "list_contains_addr", bool_type
        )
        idx_alloc = self._alloc_zeroed_membership_slot(
            "list_contains_idx_addr", int64_type
        )
        len_var = self._lower_list_membership_len(list_var)
        blocks = self._new_list_membership_blocks()
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=blocks["cond"].label),
        )
        idx_val = self._lower_list_membership_cond(
            idx_alloc, len_var, bool_type, blocks
        )
        self._lower_list_membership_body(
            list_var, list_type, idx_val, needle_var, bool_type, blocks
        )
        self._lower_list_membership_found(result_alloc, bool_type, blocks)
        self._lower_list_membership_step(idx_alloc, blocks["cond"].label, blocks)
        self._set_current_block(blocks["merge"])
        return self._load_list_membership_result(result_alloc, bool_type)

    def _alloc_zeroed_membership_slot(
        self: ListMembershipLoweringMixin, name: str, typ: HirType
    ) -> MirVar:
        slot = self._current_func.new_var(name)
        slot.type = typ
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=slot)
        )
        zero = self._zero_value(self._current_func, typ)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=slot),
            )
        )
        return slot

    def _lower_list_membership_len(
        self: ListMembershipLoweringMixin, list_var: MirVar
    ) -> MirVar:
        len_var = self._current_func.new_var("list_contains_len")
        len_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LIST_LEN,
                dest=len_var,
                lhs=MirOperand(kind="var", value=list_var),
            )
        )
        return len_var

    def _new_list_membership_blocks(
        self: ListMembershipLoweringMixin,
    ) -> _ListMembershipBlocks:
        mf = self._current_func
        return {
            "cond": mf.new_block("list_contains_cond"),
            "body": mf.new_block("list_contains_body"),
            "found": mf.new_block("list_contains_found"),
            "step": mf.new_block("list_contains_step"),
            "merge": mf.new_block("list_contains_merge"),
        }

    def _lower_list_membership_cond(
        self: ListMembershipLoweringMixin,
        idx_alloc: MirVar,
        len_var: MirVar,
        bool_type: HirPrimitiveType,
        blocks: _ListMembershipBlocks,
    ) -> MirVar:
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block = blocks["cond"]

        idx_val = mf.new_var("list_contains_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        has_next = mf.new_var("list_contains_has_next")
        has_next.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=has_next,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(kind="var", value=len_var),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_next),
            rhs=MirOperand(
                kind="const", value=(blocks["body"].label, blocks["merge"].label)
            ),
        )
        return idx_val

    def _lower_list_membership_body(
        self: ListMembershipLoweringMixin,
        list_var: MirVar,
        list_type: HirListType,
        idx_val: MirVar,
        needle_var: MirVar,
        bool_type: HirPrimitiveType,
        blocks: _ListMembershipBlocks,
    ) -> None:
        mf = self._current_func
        self._current_block = blocks["body"]
        elem_addr = mf.new_var("list_contains_elem_addr")
        elem_addr.type = list_type.inner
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
                    },
                ),
            )
        )
        elem_var = mf.new_var("list_contains_elem")
        elem_var.type = list_type.inner
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=elem_var,
                lhs=MirOperand(kind="var", value=elem_addr),
            )
        )
        matches = mf.new_var("list_contains_match")
        matches.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=matches,
                lhs=MirOperand(kind="var", value=elem_var),
                rhs=MirOperand(kind="var", value=needle_var),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=matches),
            rhs=MirOperand(
                kind="const", value=(blocks["found"].label, blocks["step"].label)
            ),
        )

    def _lower_list_membership_found(
        self: ListMembershipLoweringMixin,
        result_alloc: MirVar,
        bool_type: HirPrimitiveType,
        blocks: _ListMembershipBlocks,
    ) -> None:
        self._current_block = blocks["found"]
        true_var = self._current_func.new_var("true")
        true_var.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=true_var,
                lhs=MirOperand(kind="const", value=1, type=bool_type),
                rhs=MirOperand(kind="const", value=0, type=bool_type),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=true_var),
                rhs=MirOperand(kind="var", value=result_alloc),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=blocks["merge"].label),
        )

    def _lower_list_membership_step(
        self: ListMembershipLoweringMixin,
        idx_alloc: MirVar,
        cond_label: str,
        blocks: _ListMembershipBlocks,
    ) -> None:
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block = blocks["step"]
        step_idx = mf.new_var("list_contains_idx")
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
        next_idx = mf.new_var("list_contains_next_idx")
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

    def _load_list_membership_result(
        self: ListMembershipLoweringMixin,
        result_alloc: MirVar,
        bool_type: HirPrimitiveType,
    ) -> MirVar:
        result = self._current_func.new_var("list_contains")
        result.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result,
                lhs=MirOperand(kind="var", value=result_alloc),
            )
        )
        return result


@dataclass(slots=True)
class ListMembershipLoweringOrchestrator(ListMembershipLoweringMixin):
    """Own the list membership scan and forward state access to an explicit lowering host."""

    host: _ListMembershipHost

    @property
    @override
    def _current_func(self) -> MirFunction:
        return self.host._current_func  # pyright: ignore[reportPrivateUsage]  # narrow host contract

    @property
    @override
    def _current_block(self) -> MirBasicBlock:
        return self.host._current_block  # pyright: ignore[reportPrivateUsage]  # narrow host contract

    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None:
        self.host._current_block = value  # pyright: ignore[reportPrivateUsage]  # narrow host contract

    @override
    def _set_current_block(self, block: MirBasicBlock) -> None:
        # Switch the current block via the narrow host contract.
        self.host._set_current_block(  # pyright: ignore[reportPrivateUsage]
            block
        )

    @override
    def _zero_value(self, function: object, value_type: HirType | None) -> MirVar:
        return self.host._zero_value(  # pyright: ignore[reportPrivateUsage]  # narrow host contract
            function, value_type
        )

    @override
    def _lower_expr(
        self, expression: HirExpression
    ) -> tuple[MirVar, HirType | None]:
        return self.host._lower_expr(  # pyright: ignore[reportPrivateUsage]  # narrow host contract
            expression
        )

    def lower(
        self,
        list_expr: HirExpression,
        needle_expr: HirExpression,
        list_type: HirListType,
    ) -> MirVar:
        """Lower list membership while keeping the root responsible only for explicit dispatch."""

        return self._lower_list_membership(list_expr, needle_expr, list_type)
