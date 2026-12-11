"""MIR lowering for membership over lightweight dict views."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from cyc.hir.nodes import (
    HirExpression,
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.dict_view_membership_contract import DictViewMembershipBlocks
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = [
    "DictViewMembershipLoweringMixin",
    "DictViewMembershipLoweringOrchestrator",
    "lower_dict_view_membership",
]


def _set_current_block(host: FunctionLoweringHost, block: MirBasicBlock) -> None:
    """Switch the current block for membership lowering."""

    host._set_current_block(block)


def lower_dict_view_membership(
    host: FunctionLoweringHost,
    expr: HirExpression,
    needle_expr: HirExpression,
) -> MirVar:
    """Lower dict.values/dict.items membership through an explicit host."""

    view_type = cast(HirUnresolvedType, host._canonical_type(expr.resolved_type))
    if not host._is_dict_view_type(view_type):
        raise NotImplementedError(f"membership lowering not implemented for {view_type}")
    if view_type.name == "dict.values":
        needle_var, _ = host._lower_expr(needle_expr)
        return host._lower_dict_values_membership(expr, needle_var)
    if view_type.name == "dict.items":
        return host._lower_dict_items_membership(expr, needle_expr)
    raise NotImplementedError(f"membership lowering not implemented for {view_type}")


class DictViewMembershipLoweringMixin:
    """Lower membership over borrowed dict views without runtime view objects."""

    def _lower_dict_view_membership(
        self: object, expr: HirExpression, needle_expr: HirExpression
    ) -> MirVar:
        return lower_dict_view_membership(
            cast(FunctionLoweringHost, self), expr, needle_expr
        )

    def _lower_dict_values_membership(
        self: FunctionLoweringHost, expr: HirExpression, needle_var: MirVar
    ) -> MirVar:
        view_type = cast(HirUnresolvedType, self._canonical_type(expr.resolved_type))
        if not self._is_dict_view_type(view_type) or view_type.name != "dict.values":
            raise NotImplementedError(
                f"membership lowering not implemented for {view_type}"
            )

        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        dict_var = self._lower_dict_view_source(expr)

        result_alloc = self._alloc_initialized_slot(
            "dict_values_contains_addr", bool_type
        )
        idx_alloc = self._alloc_initialized_slot("dict_values_idx_addr", int64_type)
        len_var = self._lower_dict_values_len(dict_var)

        blocks = cast(DictViewMembershipBlocks, self._new_dict_values_membership_blocks())
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=blocks.cond.label),
        )

        idx_val = self._lower_dict_values_membership_cond(
            idx_alloc, len_var, bool_type, blocks
        )
        self._lower_dict_values_membership_body(
            expr, dict_var, idx_val, needle_var, bool_type, blocks
        )
        self._lower_dict_values_membership_found(result_alloc, bool_type, blocks)
        self._lower_dict_view_step(blocks.step, idx_alloc, blocks.cond.label)

        _set_current_block(self, blocks.merge)
        return self._load_dict_values_membership_result(result_alloc, bool_type)

    def _lower_dict_items_membership(
        self: FunctionLoweringHost, expr: HirExpression, needle_expr: HirExpression
    ) -> MirVar:
        view_type = cast(HirUnresolvedType, self._canonical_type(expr.resolved_type))
        if not self._is_dict_view_type(view_type) or view_type.name != "dict.items":
            raise NotImplementedError(
                f"membership lowering not implemented for {view_type}"
            )

        key_type = self._dict_view_key_type(view_type)
        value_type = self._dict_view_value_type(view_type)
        needle_var = self._lower_dict_items_membership_tuple_addr(needle_expr)
        needle_key = self._tuple_elem_addr(
            needle_var, key_type, 0, "dict_items_needle_key_addr"
        )
        needle_value = self._tuple_elem_addr(
            needle_var, value_type, 1, "dict_items_needle_value_addr"
        )
        key_var = self._load_view_membership_operand(
            needle_key, key_type, "dict_items_needle_key"
        )
        value_var = self._load_view_membership_operand(
            needle_value, value_type, "dict_items_needle_value"
        )

        return self._lower_dict_items_membership_scan(expr, key_var, value_var)

    def _lower_dict_items_membership_tuple_addr(
        self: FunctionLoweringHost, needle_expr: HirExpression
    ) -> MirVar:
        if self._is_lowerable_lvalue_expr(needle_expr):
            return self._lower_lvalue_addr(needle_expr)
        needle_var, _ = self._lower_expr(needle_expr)
        return needle_var

    def _lower_dict_items_membership_scan(
        self: FunctionLoweringHost,
        expr: HirExpression,
        needle_key: MirVar,
        needle_value: MirVar,
    ) -> MirVar:
        view_type = cast(HirUnresolvedType, self._canonical_type(expr.resolved_type))
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        dict_var = self._lower_dict_view_source(expr)

        result_alloc = self._alloc_initialized_slot(
            "dict_items_contains_addr", bool_type
        )
        idx_alloc = self._alloc_initialized_slot("dict_items_idx_addr", int64_type)
        len_var = self._lower_dict_view_len(dict_var, "dict_items_len")

        blocks = cast(
            DictViewMembershipBlocks,
            self._new_dict_view_membership_blocks("dict_items_contains"),
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=blocks.cond.label),
        )

        idx_val = self._lower_dict_view_membership_cond(
            idx_alloc, len_var, bool_type, blocks, "dict_items"
        )
        self._lower_dict_items_membership_body(
            view_type, dict_var, idx_val, needle_key, needle_value, bool_type, blocks
        )
        self._lower_dict_view_membership_found(result_alloc, bool_type, blocks)
        self._lower_dict_view_step(blocks.step, idx_alloc, blocks.cond.label)

        _set_current_block(self, blocks.merge)
        return self._load_dict_view_membership_result(
            result_alloc, bool_type, "dict_items_contains"
        )

    def _alloc_initialized_slot(
        self: FunctionLoweringHost, name: str, typ: HirType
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

    def _lower_dict_view_len(
        self: FunctionLoweringHost, dict_var: MirVar, name: str
    ) -> MirVar:
        len_var = self._current_func.new_var(name)
        len_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DICT_LEN,
                dest=len_var,
                lhs=MirOperand(kind="var", value=dict_var),
            )
        )
        return len_var

    def _lower_dict_values_len(self: FunctionLoweringHost, dict_var: MirVar) -> MirVar:
        return self._lower_dict_view_len(dict_var, "dict_values_len")

    def _new_dict_view_membership_blocks(
        self: FunctionLoweringHost, prefix: str
    ) -> DictViewMembershipBlocks:
        mf = self._current_func
        return DictViewMembershipBlocks(
            cond=mf.new_block(f"{prefix}_cond"),
            body=mf.new_block(f"{prefix}_body"),
            found=mf.new_block(f"{prefix}_found"),
            step=mf.new_block(f"{prefix}_step"),
            merge=mf.new_block(f"{prefix}_merge"),
        )

    def _new_dict_values_membership_blocks(
        self: FunctionLoweringHost,
    ) -> DictViewMembershipBlocks:
        return cast(
            DictViewMembershipBlocks,
            self._new_dict_view_membership_blocks("dict_values_contains"),
        )

    def _lower_dict_view_membership_cond(
        self: FunctionLoweringHost,
        idx_alloc: MirVar,
        len_var: MirVar,
        bool_type: HirPrimitiveType,
        blocks: DictViewMembershipBlocks,
        prefix: str,
    ) -> MirVar:
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        _set_current_block(self, blocks.cond)

        idx_val = mf.new_var(f"{prefix}_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        has_next = mf.new_var(f"{prefix}_has_next")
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
                kind="const", value=(blocks.body.label, blocks.merge.label)
            ),
        )
        return idx_val

    def _lower_dict_values_membership_cond(
        self: FunctionLoweringHost,
        idx_alloc: MirVar,
        len_var: MirVar,
        bool_type: HirPrimitiveType,
        blocks: DictViewMembershipBlocks,
    ) -> MirVar:
        return self._lower_dict_view_membership_cond(
            idx_alloc, len_var, bool_type, blocks, "dict_values"
        )

    def _lower_dict_values_membership_body(
        self: FunctionLoweringHost,
        expr: HirExpression,
        dict_var: MirVar,
        idx_val: MirVar,
        needle_var: MirVar,
        bool_type: HirPrimitiveType,
        blocks: DictViewMembershipBlocks,
    ) -> None:
        view_type = cast(HirUnresolvedType, self._canonical_type(expr.resolved_type))
        value_type = self._dict_view_value_type(view_type)
        mf = self._current_func
        _set_current_block(self, blocks.body)

        value_var = self._lower_dict_view_value(dict_var, value_type, idx_val)
        matches = mf.new_var("dict_values_match")
        matches.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=matches,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="var", value=needle_var),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=matches),
            rhs=MirOperand(
                kind="const", value=(blocks.found.label, blocks.step.label)
            ),
        )

    def _lower_dict_items_membership_body(
        self: FunctionLoweringHost,
        view_type: HirType,
        dict_var: MirVar,
        idx_val: MirVar,
        needle_key: MirVar,
        needle_value: MirVar,
        bool_type: HirPrimitiveType,
        blocks: DictViewMembershipBlocks,
    ) -> None:
        if not isinstance(view_type, HirUnresolvedType):
            raise TypeError("dict items membership requires a resolved view type")
        key_type = self._dict_view_key_type(view_type)
        value_type = self._dict_view_value_type(view_type)
        mf = self._current_func
        _set_current_block(self, blocks.body)

        key_var = self._lower_dict_view_key(dict_var, key_type, idx_val)
        key_matches = mf.new_var("dict_items_key_match")
        key_matches.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=key_matches,
                lhs=MirOperand(kind="var", value=key_var),
                rhs=MirOperand(kind="var", value=needle_key),
            )
        )

        value_var = self._lower_dict_view_value(dict_var, value_type, idx_val)
        value_matches = mf.new_var("dict_items_value_match")
        value_matches.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=value_matches,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="var", value=needle_value),
            )
        )

        item_matches = mf.new_var("dict_items_match")
        item_matches.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.AND,
                dest=item_matches,
                lhs=MirOperand(kind="var", value=key_matches),
                rhs=MirOperand(kind="var", value=value_matches),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=item_matches),
            rhs=MirOperand(
                kind="const", value=(blocks.found.label, blocks.step.label)
            ),
        )

    def _lower_dict_view_membership_found(
        self: FunctionLoweringHost,
        result_alloc: MirVar,
        bool_type: HirPrimitiveType,
        blocks: DictViewMembershipBlocks,
    ) -> None:
        true_var = self._current_func.new_var("true")
        true_var.type = bool_type
        _set_current_block(self, blocks.found)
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
            lhs=MirOperand(kind="const", value=blocks.merge.label),
        )

    def _lower_dict_values_membership_found(
        self: FunctionLoweringHost,
        result_alloc: MirVar,
        bool_type: HirPrimitiveType,
        blocks: DictViewMembershipBlocks,
    ) -> None:
        self._lower_dict_view_membership_found(result_alloc, bool_type, blocks)

    def _load_dict_view_membership_result(
        self: FunctionLoweringHost,
        result_alloc: MirVar,
        bool_type: HirPrimitiveType,
        name: str,
    ) -> MirVar:
        result = self._current_func.new_var(name)
        result.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result,
                lhs=MirOperand(kind="var", value=result_alloc),
            )
        )
        return result

    def _load_dict_values_membership_result(
        self: FunctionLoweringHost,
        result_alloc: MirVar,
        bool_type: HirPrimitiveType,
    ) -> MirVar:
        return self._load_dict_view_membership_result(
            result_alloc, bool_type, "dict_values_contains"
        )

    def _load_view_membership_operand(
        self: FunctionLoweringHost,
        addr: MirVar,
        typ: HirType,
        name: str,
    ) -> MirVar:
        value = self._current_func.new_var(name)
        value.type = typ
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value,
                lhs=MirOperand(kind="var", value=addr),
            )
        )
        return value


@dataclass(slots=True)
class DictViewMembershipLoweringOrchestrator(DictViewMembershipLoweringMixin):
    """Own dict view membership scanning and forward narrow lowering host capabilities."""

    host: FunctionLoweringHost

    @property
    def _current_func(self) -> MirFunction:
        return self.host._current_func

    @property
    def _current_block(self) -> MirBasicBlock:
        return self.host._current_block

    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None:
        self.host._current_block = value

    def _set_current_block(self, block: MirBasicBlock) -> None:
        # Switch the current block through the narrow host contract.
        self.host._set_current_block(
            block
        )

    def _canonical_type(self, typ: HirType | None) -> HirType | None:
        return self.host._canonical_type(
            typ
        )

    def _dict_view_key_type(self, view_type: HirUnresolvedType) -> HirType:
        return self.host._dict_view_key_type(
            view_type
        )

    def _dict_view_value_type(self, view_type: HirUnresolvedType) -> HirType:
        return self.host._dict_view_value_type(
            view_type
        )

    def _is_dict_view_type(self, typ: HirType | None) -> bool:
        return self.host._is_dict_view_type(
            typ
        )

    def _is_lowerable_lvalue_expr(self, expression: HirExpression) -> bool:
        return self.host._is_lowerable_lvalue_expr(
            expression
        )

    def _lower_expr(
        self, expression: HirExpression
    ) -> tuple[MirVar, HirType | None]:
        return self.host._lower_expr(
            expression
        )

    def _lower_lvalue_addr(self, expression: HirExpression) -> MirVar:
        return self.host._lower_lvalue_addr(
            expression
        )

    def _lower_dict_view_source(self, expr: HirExpression) -> MirVar:
        return self.host._lower_dict_view_source(
            expr
        )

    def _tuple_elem_addr(
        self,
        tuple_var: MirVar,
        elem_type: HirType,
        index: int,
        name: str,
    ) -> MirVar:
        return self.host._tuple_elem_addr(
            tuple_var, elem_type, index, name
        )

    def _zero_value(self, function: MirFunction, value_type: HirType | None) -> MirVar:
        return self.host._zero_value(
            function, value_type
        )

    def _lower_dict_view_key(
        self, dict_var: MirVar, key_type: HirType, idx_val: MirVar
    ) -> MirVar:
        return self.host._lower_dict_view_key(
            dict_var, key_type, idx_val
        )

    def _lower_dict_view_value(
        self, dict_var: MirVar, value_type: HirType, idx_val: MirVar
    ) -> MirVar:
        return self.host._lower_dict_view_value(
            dict_var, value_type, idx_val
        )

    def _lower_dict_view_step(
        self,
        step_block: MirBasicBlock,
        idx_alloc: MirVar,
        cond_label: str,
    ) -> None:
        """Forward step-block emission capabilities for dict-view scans."""

        self.host._lower_dict_view_step(step_block, idx_alloc, cond_label)

    def lower(
        self,
        expr: HirExpression,
        needle_expr: HirExpression,
    ) -> MirVar:
        """Lower dict view membership while keeping the root responsible only for explicit dispatch."""

        return lower_dict_view_membership(
            cast(FunctionLoweringHost, cast(object, self)), expr, needle_expr
        )
