"""MIR lowering helpers for structured control flow."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast, override

from cyc.hir.const_eval import ConstEvalError, eval_const_expr
from cyc.hir.match_narrowing import match_narrowing_key
from cyc.hir.nodes import (
    HirBinOp,
    HirExpression,
    HirIf,
    HirIsinstance,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirStatement,
    HirType,
    HirUnaryOp,
    HirVariantType,
    HirWhile,
)
from cyc.mir.control_flow_static_conditions import (
    ControlFlowStaticConditionHost,
    predeclared_variant_union_decls,
    static_condition_bool,
    static_isinstance_bool,
    static_type_matches_isinstance,
)
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.match_binding_lowering import MatchBindingLoweringMixin
from cyc.mir.match_control_flow import MatchLoweringMixin
from cyc.mir.match_control_flow_host import MatchControlFlowHost
from cyc.mir.match_variant_subset import MatchVariantSubsetLoweringMixin

__all__: list[str] = ["ControlFlowLoweringMixin", "ControlFlowLoweringOrchestrator"]


@dataclass(slots=True)
class ControlFlowLoweringOrchestrator:
    """拥有结构化控制流入口，并将内核保持在对应职责 fragment。"""

    host: MatchControlFlowHost

    def ensure_i1(self, value: MirVar) -> MirVar:
        """将条件值收窄为 i1。"""

        return ControlFlowLoweringMixin._ensure_i1(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, value
        )

    def lower_if_body(self, body: list[HirStatement]) -> None:
        """降低一个带 scope 的 if body。"""

        ControlFlowLoweringMixin._lower_if_body(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, body
        )

    def push_if_condition_narrowings(
        self,
        conditions: list[HirExpression],
        *,
        truthy: bool,
    ) -> None:
        """压入 if 条件的失败分支 narrowing。"""

        ControlFlowLoweringMixin._push_if_condition_narrowings(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, conditions, truthy=truthy
        )

    def push_if_isinstance_narrowing(
        self,
        condition: HirExpression,
        *,
        truthy: bool,
    ) -> None:
        """压入单个 isinstance narrowing。"""

        ControlFlowLoweringMixin._push_if_isinstance_narrowing(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, condition, truthy=truthy
        )

    def if_isinstance_narrowing(
        self,
        condition: HirExpression,
        *,
        truthy: bool,
    ) -> dict[str, MirVar | None] | None:
        """计算单个 isinstance 条件的 narrowing。"""

        return ControlFlowLoweringMixin._if_isinstance_narrowing(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, condition, truthy=truthy
        )

    def lower_if_isinstance_narrowed_var(
        self,
        condition: HirIsinstance,
        *,
        truthy: bool,
    ) -> MirVar | None:
        """降低 isinstance 分支中的 variant narrowing 绑定。"""

        return ControlFlowLoweringMixin._lower_if_isinstance_narrowed_var(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, condition, truthy=truthy
        )

    def lower_variant_subset_binding_value(
        self,
        subject_type: HirVariantType,
        subject_value: MirVar,
        bind_type: HirVariantType,
    ) -> MirVar:
        """降低 variant 子集绑定值。"""

        return MatchVariantSubsetLoweringMixin._lower_variant_subset_binding_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 通过窄 match-variant host contract 调用 fragment 内核
            self.host, subject_type, subject_value, bind_type
        )

    def emit_variant_subset_binding_case(
        self,
        *,
        subject_type: HirVariantType,
        subject_value: MirVar,
        bind_type: HirVariantType,
        merge_block: MirBasicBlock,
        result_slot: MirVar,
        source_index: int,
        target_index: int,
        member_type: HirType,
    ) -> None:
        """发射一个 variant subset binding case。"""

        MatchVariantSubsetLoweringMixin._emit_variant_subset_binding_case(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 通过窄 match-variant host contract 调用 fragment 内核
            self.host,
            subject_type=subject_type,
            subject_value=subject_value,
            bind_type=bind_type,
            merge_block=merge_block,
            result_slot=result_slot,
            source_index=source_index,
            target_index=target_index,
            member_type=member_type,
        )

    def lower_match_binding_subject_addr(
        self, subject_slot: MirVar, bind_type: HirType, case: HirMatchCase
    ) -> MirVar | None:
        """尝试复用 match subject 作为绑定地址。"""

        return MatchBindingLoweringMixin._lower_match_binding_subject_addr(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 通过窄 match-binding host contract 调用 fragment 内核
            self.host, subject_slot, bind_type, case
        )

    def lower_match_binding_addr(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        bind_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None:
        """尝试取得 variant/class match member 地址。"""

        return MatchBindingLoweringMixin._lower_match_binding_addr(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 通过窄 match-binding host contract 调用 fragment 内核
            self.host, stmt, subject_slot, bind_type, case
        )

    def lower_match_binding_value(
        self, stmt: HirMatch, subject_value: MirVar, bind_type: HirType
    ) -> MirVar:
        """将 match subject 值转换为绑定类型。"""

        return MatchBindingLoweringMixin._lower_match_binding_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 通过窄 match-binding host contract 调用 fragment 内核
            self.host, stmt, subject_value, bind_type
        )

    def lower_match_binding_value_for_subject_type(
        self, subject_type: HirType, subject_value: MirVar, bind_type: HirType
    ) -> MirVar:
        """按已解析 subject 类型转换 match binding 值。"""

        return MatchBindingLoweringMixin._lower_match_binding_value_for_subject_type(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 通过窄 match-binding host contract 调用 fragment 内核
            self.host, subject_type, subject_value, bind_type
        )

    def match_binding_callable_storage_metadata(
        self, bind_type: HirType
    ) -> dict[str, object]:
        """返回 match binding callable storage metadata。"""

        return MatchBindingLoweringMixin._match_binding_callable_storage_metadata(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 通过窄 match-binding host contract 调用 fragment 内核
            self.host, bind_type
        )

    def mark_match_binding_clean_callable_value(
        self, var: MirVar, bind_type: HirType
    ) -> None:
        """标记 match binding 产生的 callable 值为 clean storage。"""

        MatchBindingLoweringMixin._mark_match_binding_clean_callable_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 通过窄 match-binding host contract 调用 fragment 内核
            self.host, var, bind_type
        )

    def lower_static_condition_effects(self, expression: HirExpression) -> None:
        """降低静态条件中仍需执行的表达式副作用。"""

        ControlFlowLoweringMixin._lower_static_condition_effects(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, expression
        )

    def preallocate_variant_union_locals(self, statement: HirStatement) -> None:
        """预分配 variant union 局部槽。"""

        ControlFlowLoweringMixin._preallocate_variant_union_locals(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, statement
        )

    def preallocate_type_object_union_locals(self, statement: HirStatement) -> None:
        """预分配 type-object union 局部槽。"""

        ControlFlowLoweringMixin._preallocate_type_object_union_locals(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, statement
        )

    def lower_static_true_while(self, statement: HirWhile) -> None:
        """降低静态真 while 循环。"""

        ControlFlowLoweringMixin._lower_static_true_while(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, statement
        )

    def static_condition_bool(self, expression: HirExpression) -> bool | None:
        """查询静态条件值。"""

        return ControlFlowLoweringMixin._static_condition_bool(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, expression
        )

    def static_isinstance_bool(self, expression: HirExpression) -> bool | None:
        """查询静态 isinstance 条件值。"""

        return ControlFlowLoweringMixin._static_isinstance_bool(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, expression
        )

    def static_type_matches_isinstance(
        self,
        subject_type: HirType,
        target_type: HirType,
    ) -> bool | None:
        """查询两个类型是否满足静态 isinstance。"""

        return ControlFlowLoweringMixin._static_type_matches_isinstance(  # pyright: ignore[reportPrivateUsage]  # 通过窄 host contract 调用 fragment 内核
            self.host, subject_type, target_type
        )

    def lower_if(self, stmt: HirIf) -> None:
        """降低 if/elif/else，并保留原有 narrowing 与 cleanup 语义。"""

        ControlFlowLoweringMixin.lower_if(self.host, stmt)

    def lower_match(self, stmt: HirMatch) -> None:
        """降低 match/case，并保留模式绑定与 guard CFG 语义。"""

        ControlFlowLoweringMixin.lower_match(self.host, stmt)

    def lower_match_subject_slot(
        self, stmt: HirMatch
    ) -> tuple[MirVar, HirType]:
        """为 match subject 建立窄化和存储槽。"""

        return MatchLoweringMixin._lower_match_subject_slot(  # pyright: ignore[reportPrivateUsage]  # 通过 match host contract 调用 subject-slot fragment
            self.host, stmt
        )

    def match_case_is_statically_unreachable(
        self, subject_type: HirType, case: HirMatchCase
    ) -> bool:
        """判断 match case 是否因 tuple 形状而静态不可达。"""

        return MatchLoweringMixin._match_case_is_statically_unreachable(  # pyright: ignore[reportPrivateUsage]  # 通过 match host contract 调用 fragment
            self.host, subject_type, case
        )

    def lower_match_case_body(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
        subject_slot: MirVar,
        subject_type: HirType,
    ) -> None:
        """降低一个 match case 的绑定、body 和 scope cleanup。"""

        MatchLoweringMixin._lower_match_case_body(  # pyright: ignore[reportPrivateUsage]  # 通过 match host contract 调用 fragment
            self.host, stmt, case, subject_slot, subject_type
        )

    def match_case_narrowed_subject_name(self, case: HirMatchCase) -> str | None:
        """返回 match case 的 narrowing 绑定名。"""

        return MatchLoweringMixin._match_case_narrowed_subject_name(  # pyright: ignore[reportPrivateUsage]  # 通过 match host contract 调用 fragment
            self.host, case
        )

    def match_pattern_bind_names(self, case: HirMatchCase) -> list[str]:
        """收集 match pattern 的绑定名。"""

        return MatchLoweringMixin._match_pattern_bind_names(  # pyright: ignore[reportPrivateUsage]  # 通过 match host contract 调用 fragment
            self.host, case
        )

    def push_match_case_narrowing(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
        narrowed_var: MirVar | None,
    ) -> None:
        """压入 match case 的 subject narrowing。"""

        MatchLoweringMixin._push_match_case_narrowing(  # pyright: ignore[reportPrivateUsage]  # 通过 match host contract 调用 fragment
            self.host, stmt, case, narrowed_var
        )

    def lower_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        """降低一个 match case 的模式条件。"""

        return MatchLoweringMixin._lower_match_case_condition(  # pyright: ignore[reportPrivateUsage]  # 通过 match host contract 调用 fragment
            self.host, subject_slot, subject_type, case
        )

    def lower_literal_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        subject_expr: HirNameRef,
        case: HirMatchCase,
    ) -> MirVar:
        """降低 literal match case 条件。"""

        return MatchLoweringMixin._lower_literal_match_case_condition(  # pyright: ignore[reportPrivateUsage]  # 通过 match host contract 调用 fragment
            self.host, subject_slot, subject_type, subject_expr, case
        )

    def lower_literal_pattern_condition(
        self,
        value_addr: MirVar,
        value_type: HirType,
        literal_expr: HirExpression,
        subject_expr: HirNameRef | None = None,
    ) -> MirVar:
        """降低 literal pattern 的比较条件。"""

        return MatchLoweringMixin._lower_literal_pattern_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 通过 match-pattern host contract 调用 fragment
            self.host,
            value_addr,
            value_type,
            literal_expr,
            subject_expr=subject_expr,
        )

    def lower_tuple_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        """降低 tuple match case 条件。"""

        return MatchLoweringMixin._lower_tuple_match_case_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 通过 match-pattern host contract 调用 fragment
            self.host, subject_slot, subject_type, case
        )

    def lower_class_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        """降低 class match case 条件。"""

        return MatchLoweringMixin._lower_class_match_case_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 通过 match-pattern host contract 调用 fragment
            self.host, subject_slot, subject_type, case
        )

    def bind_match_case_narrowed_subject(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None:
        """建立 match case 的 narrowed subject。"""

        return MatchLoweringMixin._bind_match_case_narrowed_subject(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 通过 match-binding host contract 调用 fragment
            self.host, stmt, subject_slot, subject_type, case
        )

    def bind_match_case_value(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """绑定 match case 的显式值。"""

        MatchLoweringMixin._bind_match_case_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 通过 match-binding host contract 调用 fragment
            self.host, stmt, subject_slot, subject_type, case
        )

    def bind_tuple_match_case_values(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """绑定 tuple pattern 的子值。"""

        MatchLoweringMixin._bind_tuple_match_case_values(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 通过 match-pattern host contract 调用 fragment
            self.host, subject_slot, subject_type, case
        )

    def bind_class_match_case_values(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """绑定 class pattern 的字段值。"""

        MatchLoweringMixin._bind_class_match_case_values(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 通过 match-pattern host contract 调用 fragment
            self.host, subject_slot, subject_type, case
        )

    def lower_while(self, stmt: HirWhile) -> None:
        """降低 while 循环，并保留静态条件优化。"""

        ControlFlowLoweringMixin.lower_while(self.host, stmt)

    def lower_break(self) -> None:
        """降低 break，并通过 host 维持 finally/catch cleanup 边界。"""

        ControlFlowLoweringMixin.lower_break(self.host)

    def lower_continue(self) -> None:
        """降低 continue，并通过 host 维持 finally/catch cleanup 边界。"""

        ControlFlowLoweringMixin.lower_continue(self.host)


class ControlFlowLoweringMixin(MatchLoweringMixin):
    """Lower if/elif/else, while, and loop control statements."""

    def lower_if(self: MatchControlFlowHost, stmt: HirIf) -> None:
        """通过公开职责入口降低 if/elif/else。"""

        ControlFlowLoweringMixin._lower_if(self, stmt)

    def lower_match(self: MatchControlFlowHost, stmt: HirMatch) -> None:
        """通过公开职责入口降低 match/case。"""

        MatchLoweringMixin._lower_match(self, stmt)

    def lower_while(self: MatchControlFlowHost, stmt: HirWhile) -> None:
        """通过公开职责入口降低 while。"""

        ControlFlowLoweringMixin._lower_while(self, stmt)

    def lower_break(self: MatchControlFlowHost) -> None:
        """通过公开职责入口降低 break。"""

        ControlFlowLoweringMixin._lower_break(self)

    def lower_continue(self: MatchControlFlowHost) -> None:
        """通过公开职责入口降低 continue。"""

        ControlFlowLoweringMixin._lower_continue(self)

    if TYPE_CHECKING:

        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...

        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...

    @override
    def _ensure_i1(self: MatchControlFlowHost, val: MirVar) -> MirVar:
        """Ensure a value is i1 by comparing with 0."""
        mf = self._current_func
        cmp_v = mf.new_var("cmp")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_NE,
                dest=cmp_v,
                lhs=MirOperand(kind="var", value=val),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return cmp_v

    @override
    def _lower_if(self: MatchControlFlowHost, stmt: HirIf) -> None:
        mf = self._current_func
        self._preallocate_variant_union_locals(stmt)
        merge_block = None

        def ensure_merge_block() -> MirBasicBlock:
            nonlocal merge_block
            if merge_block is None:
                merge_block = mf.new_block("merge")
            return merge_block

        def branch_to_merge() -> None:
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=ensure_merge_block().label),
                )

        branch_specs = [(stmt.cond, stmt.then_body), *stmt.elif_clauses]
        static_branch_selected = False
        failed_conditions: list[HirExpression] = []
        for i, (cond, body) in enumerate(branch_specs):
            if self._current_block.terminator is not None:
                break

            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            cond_value = self._static_condition_bool(cond)
            del self._match_narrowing_stack[narrowing_len:]
            if cond_value is not None:
                self._lower_static_condition_effects(cond)
                if self._current_block.terminator is not None:
                    break
                if cond_value is False:
                    failed_conditions.append(cond)
                    continue
                narrowing_len = len(self._match_narrowing_stack)
                self._push_if_condition_narrowings(failed_conditions, truthy=False)
                self._push_if_isinstance_narrowing(cond, truthy=True)
                try:
                    self._lower_if_body(body)
                finally:
                    del self._match_narrowing_stack[narrowing_len:]
                if merge_block is not None:
                    branch_to_merge()
                static_branch_selected = True
                break

            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            cond_val, _ = self._lower_expr(cond)
            del self._match_narrowing_stack[narrowing_len:]
            cond_i1 = self._ensure_i1(cond_val)
            then_block = mf.new_block("then" if i == 0 else f"elif{i - 1}_body")
            if i + 1 < len(branch_specs):
                next_block = mf.new_block(f"elif{i}")
            elif stmt.else_body:
                next_block = mf.new_block("else")
            else:
                next_block = ensure_merge_block()
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=cond_i1),
                rhs=MirOperand(
                    kind="const", value=(then_block.label, next_block.label)
                ),
            )

            self._current_block = then_block
            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            self._push_if_isinstance_narrowing(cond, truthy=True)
            try:
                self._lower_if_body(body)
            finally:
                del self._match_narrowing_stack[narrowing_len:]
            branch_to_merge()
            self._current_block = next_block
            failed_conditions.append(cond)

        if self._current_block.terminator is None and not static_branch_selected:
            if stmt.else_body:
                narrowing_len = len(self._match_narrowing_stack)
                self._push_if_condition_narrowings(failed_conditions, truthy=False)
                try:
                    self._lower_if_body(stmt.else_body)
                finally:
                    del self._match_narrowing_stack[narrowing_len:]
            if merge_block is not None and self._current_block is not merge_block:
                branch_to_merge()
        if merge_block is not None:
            self._current_block = merge_block

    @override
    def _lower_if_body(self: MatchControlFlowHost, body: list[HirStatement]) -> None:
        self._enter_scope()
        for s in body:
            self._lower_stmt(s)
            if self._current_block.terminator is not None:
                break
        self._leave_scope()

    @override
    def _push_if_condition_narrowings(
        self: MatchControlFlowHost,
        conditions: list[HirExpression],
        *,
        truthy: bool,
    ) -> None:
        for cond in conditions:
            self._push_if_isinstance_narrowing(cond, truthy=truthy)

    @override
    def _push_if_isinstance_narrowing(
        self: MatchControlFlowHost,
        cond: HirExpression,
        *,
        truthy: bool,
    ) -> None:
        self._match_narrowing_stack.append(
            self._if_isinstance_narrowing(cond, truthy=truthy) or {}
        )

    @override
    def _if_isinstance_narrowing(
        self: MatchControlFlowHost,
        cond: HirExpression,
        *,
        truthy: bool,
    ) -> dict[str, MirVar | None] | None:
        if isinstance(cond, HirUnaryOp) and cond.op == "not":
            return self._if_isinstance_narrowing(cond.operand, truthy=not truthy)
        if not isinstance(cond, HirIsinstance):
            return None
        key = match_narrowing_key(cond.expr)
        if key is None:
            return None
        narrowed_var = self._lower_if_isinstance_narrowed_var(cond, truthy=truthy)
        if narrowed_var is None:
            return None
        return {key: narrowed_var}

    @override
    def _lower_if_isinstance_narrowed_var(
        self: MatchControlFlowHost, cond: HirIsinstance, *, truthy: bool
    ) -> MirVar | None:
        source_slot = self._match_narrowed_expr_var(cond.expr)
        source_type = (
            cast(HirType | None, source_slot.type) if source_slot is not None else None
        )
        subject_type = self._canonical_type(
            source_type or cond.expr.resolved_type
        )
        target_type = self._canonical_type(cond.type)
        if not isinstance(subject_type, HirVariantType):
            return None
        if target_type is None:
            return None
        matching_indexes = set(self._variant_member_indexes(subject_type, target_type))
        if not matching_indexes or len(matching_indexes) == len(subject_type.members):
            return None
        selected_indexes = [
            index
            for index in range(len(subject_type.members))
            if (index in matching_indexes) is truthy
        ]
        if not selected_indexes or len(selected_indexes) == len(subject_type.members):
            return None
        if source_slot is None:
            if not self._is_lowerable_lvalue_expr(cond.expr):
                return None
            source_slot = self._lower_lvalue_addr(cond.expr)
        if len(selected_indexes) > 1:
            subject_value = self._current_func.new_var("if_isinstance_subject")
            subject_value.type = subject_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=subject_value,
                    lhs=MirOperand(kind="var", value=source_slot),
                )
            )
            narrowed_members: list[HirType] = []
            for index in selected_indexes:
                narrowed_member = self._canonical_type(subject_type.members[index])
                if narrowed_member is None:
                    return None
                narrowed_members.append(narrowed_member)
            narrowed_type = HirVariantType(members=narrowed_members)
            narrowed_value = self._lower_variant_subset_binding_value(
                subject_type, subject_value, narrowed_type
            )
            narrowed_slot = self._current_func.new_var("if_isinstance_bind_addr")
            narrowed_slot.type = narrowed_type
            self._mark_clean_callable_storage_abi(narrowed_slot, narrowed_type)
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=narrowed_slot)
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=narrowed_value),
                    rhs=MirOperand(kind="var", value=narrowed_slot),
                )
            )
            return narrowed_slot
        member_index = selected_indexes[0]
        member_type = self._canonical_type(subject_type.members[member_index])
        if member_type is None:
            return None
        if self._is_none_type(member_type):
            return None
        if self._is_class_value_variant_member(member_type):
            member_addr = self._current_func.new_var("if_isinstance_bind_addr")
            member_addr.type = member_type
            member_addr.type_hint = self._variant_method_receiver_class(member_type)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.VARIANT_MEMBER_ADDR,
                    dest=member_addr,
                    lhs=MirOperand(kind="var", value=source_slot),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "variant_type": subject_type,
                            "member_index": member_index,
                            "member_type": member_type,
                        },
                    ),
                )
            )
            return member_addr
        subject_value = self._current_func.new_var("if_isinstance_subject")
        subject_value.type = subject_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_value,
                lhs=MirOperand(kind="var", value=source_slot),
            )
        )
        narrowed_value = self._current_func.new_var("if_isinstance_bind")
        narrowed_value.type = member_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_UNWRAP,
                dest=narrowed_value,
                lhs=MirOperand(kind="var", value=subject_value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": subject_type,
                        "member_index": member_index,
                        "member_type": member_type,
                        **self._match_binding_callable_storage_metadata(member_type),
                    },
                ),
            )
        )
        self._mark_clean_callable_storage_abi(narrowed_value, member_type)
        self._mark_match_binding_clean_callable_value(narrowed_value, member_type)
        narrowed_slot = self._current_func.new_var("if_isinstance_bind_addr")
        narrowed_slot.type = member_type
        self._mark_clean_callable_storage_abi(narrowed_slot, member_type)
        self._mark_match_binding_clean_callable_value(narrowed_slot, member_type)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=narrowed_slot)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=narrowed_value),
                rhs=MirOperand(kind="var", value=narrowed_slot),
            )
        )
        return narrowed_slot

    @override
    def _static_condition_bool(
        self: MatchControlFlowHost, expr: HirExpression
    ) -> bool | None:
        host = cast(ControlFlowStaticConditionHost, cast(object, self))
        return static_condition_bool(host, expr)

    @override
    def _lower_static_condition_effects(
        self: MatchControlFlowHost, expr: HirExpression
    ) -> None:
        try:
            _ = eval_const_expr(expr)
            return
        except ConstEvalError as exc:
            _ = exc
        if isinstance(expr, HirUnaryOp) and expr.op == "not":
            self._lower_static_condition_effects(expr.operand)
            return
        if isinstance(expr, HirBinOp) and expr.op in ("and", "or"):
            left_value = self._static_condition_bool(expr.left)
            self._lower_static_condition_effects(expr.left)
            if self._current_block.terminator is not None:
                return
            if (
                expr.op == "and"
                and left_value is True
                or expr.op == "or"
                and left_value is False
            ):
                self._lower_static_condition_effects(expr.right)
            return
        if isinstance(expr, HirIsinstance):
            _ = self._lower_expr(expr.expr)
            return
        _ = self._lower_expr(expr)

    @override
    def _static_isinstance_bool(
        self: MatchControlFlowHost, expr: HirExpression
    ) -> bool | None:
        host = cast(ControlFlowStaticConditionHost, cast(object, self))
        return static_isinstance_bool(host, expr)

    @override
    def _static_type_matches_isinstance(
        self: MatchControlFlowHost,
        subject_type: HirType,
        target_type: HirType,
    ) -> bool | None:
        host = cast(ControlFlowStaticConditionHost, cast(object, self))
        return static_type_matches_isinstance(host, subject_type, target_type)

    @override
    def _preallocate_variant_union_locals(
        self: MatchControlFlowHost, stmt: HirStatement
    ) -> None:
        for decl in predeclared_variant_union_decls(stmt):
            if decl.name in self._var_map:
                continue
            decl_type = decl.resolved_type or decl.type_annotation
            if decl_type is None:
                continue
            alloc_var = MirVar(name=f"%{decl.name}_addr", type=decl_type)
            self._current_func.locals.append(alloc_var)
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var)
            )
            self._var_map[decl.name] = alloc_var
            self._register_owned_variant(decl.name, decl_type)

    @override
    def _preallocate_type_object_union_locals(
        self: MatchControlFlowHost, stmt: HirStatement
    ) -> None:
        self._preallocate_variant_union_locals(stmt)

    @override
    def _lower_while(self: MatchControlFlowHost, stmt: HirWhile) -> None:
        cond_value = self._static_condition_bool(stmt.cond)
        if cond_value is False:
            self._lower_static_condition_effects(stmt.cond)
            return
        if cond_value is True:
            self._lower_static_true_while(stmt)
            return

        mf = self._current_func
        cond_block = mf.new_block("while_cond")
        body_block = mf.new_block("while_body")
        merge_block = mf.new_block("while_merge")

        self._loop_stack.append(self._loop_info(merge_block.label, cond_block.label))

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block
        cond_val, _ = self._lower_expr(stmt.cond)
        cond_i1 = self._ensure_i1(cond_val)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_i1),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=cond_block.label),
            )

        self._current_block = merge_block
        _ = self._loop_stack.pop()

    @override
    def _lower_static_true_while(
        self: MatchControlFlowHost, stmt: HirWhile
    ) -> None:
        mf = self._current_func
        cond_block = mf.new_block("while_cond")
        body_block = mf.new_block("while_body")
        merge_block = mf.new_block("while_merge")

        loop_info = self._loop_info(merge_block.label, cond_block.label)
        self._loop_stack.append(loop_info)

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block
        self._lower_static_condition_effects(stmt.cond)
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=body_block.label),
            )

        self._current_block = body_block
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
            if self._current_block.terminator is not None:
                break
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=cond_block.label),
            )

        _ = self._loop_stack.pop()
        if not loop_info["break_emitted"]:
            merge_block.terminator = MirInstr(opcode=Opcode.TRAP)
        self._current_block = merge_block

    @override
    def _lower_break(self: MatchControlFlowHost) -> None:
        if self._loop_stack:
            info = self._loop_stack[-1]
            self._emit_finally_override_exception_cleanup()
            self._emit_zero_cost_finally_override_exception_cleanup()
            if self._current_block.terminator is not None:
                return
            self._emit_active_finally_bodies()
            if self._current_block.terminator is not None:
                return
            # break 可能直接离开 except handler；先消费当前异常，再跳出循环。
            self._emit_active_zero_cost_end_catch()
            self._emit_control_flow_cleanup(info)
            info["break_emitted"] = True
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind="const", value=info["merge"])
            )

    @override
    def _lower_continue(self: MatchControlFlowHost) -> None:
        if self._loop_stack:
            info = self._loop_stack[-1]
            self._emit_finally_override_exception_cleanup()
            self._emit_zero_cost_finally_override_exception_cleanup()
            if self._current_block.terminator is not None:
                return
            self._emit_active_finally_bodies()
            if self._current_block.terminator is not None:
                return
            # continue 与 break 具有相同的 catch 生命周期边界。
            self._emit_active_zero_cost_end_catch()
            self._emit_control_flow_cleanup(info)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind="const", value=info["continue"])
            )
