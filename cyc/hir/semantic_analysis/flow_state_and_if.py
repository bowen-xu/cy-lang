"""The state_and_if responsibility slice of flow inference."""

from __future__ import annotations

from abc import ABC
from collections.abc import Sequence
from typing import TYPE_CHECKING, override

from cyc.hir.expression_nodes import HirExpression, HirIsinstance, HirUnaryOp
from cyc.hir.match_narrowing import match_narrowing_key
from cyc.hir.semantic_analysis.flow_contract import FlowState
from cyc.hir.statement_nodes import HirIf, HirStatement, HirVarDecl
from cyc.hir.type_nodes import HirType, HirUnionType, HirVariantType

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.flow_contract import FlowInferenceContext

    class _FlowInferenceMixinBase(FlowInferenceContext, ABC):
        pass
else:

    class _FlowInferenceMixinBase:
        pass


__all__: list[str] = ["FlowStateAndIfInferenceMixin"]


class FlowStateAndIfInferenceMixin(_FlowInferenceMixinBase, ABC):
    """Encapsulate the state_and_if phase of flow inference."""

    @override
    def _flow_snapshot(self: FlowInferenceContext) -> FlowState:
        return FlowState(
            set(self._assigned),
            set(self._deleted_refs),
            set(self._destructor_local_constructor_receivers),
            set(self._destructor_self_ref_receivers),
        )

    @override
    def _flow_restore(
        self: FlowInferenceContext,
        snapshot: FlowState,
    ) -> None:
        self._assigned.clear()
        self._assigned.update(snapshot.assigned)
        self._deleted_refs.clear()
        self._deleted_refs.update(snapshot.deleted_refs)
        self._destructor_local_constructor_receivers.clear()
        self._destructor_local_constructor_receivers.update(
            snapshot.local_constructor_receivers
        )
        self._destructor_self_ref_receivers.clear()
        self._destructor_self_ref_receivers.update(snapshot.self_ref_receivers)

    @override
    def _flow_intersection(
        self: FlowInferenceContext,
        snapshots: Sequence[FlowState],
    ) -> FlowState:
        return FlowState.intersection(snapshots)

    @override
    def _infer_flow_body(
        self: FlowInferenceContext,
        body: list[HirStatement],
    ) -> FlowState:
        for stmt in body:
            self._infer_stmt(stmt)
            if self._stmt_stops_current_flow(stmt):
                break
        return self._flow_snapshot()

    @override
    def _infer_if_stmt(self: FlowInferenceContext, stmt: HirIf) -> None:
        self._infer_predeclared_variant_unions(stmt)
        incoming = self._flow_snapshot()
        self._infer_expr(stmt.cond)
        self._flow_restore(incoming)
        fallthrough_states: list[FlowState] = []
        fallthrough_possible = True
        failed_conditions: list[HirExpression] = []

        cond_value = self._const_bool(stmt.cond)
        if cond_value is not False:
            self._flow_restore(incoming)
            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            self._push_if_isinstance_narrowing(stmt.cond, truthy=True)
            try:
                branch_state = self._infer_flow_body(stmt.then_body)
            finally:
                del self._match_narrowing_stack[narrowing_len:]
            if self._block_can_fallthrough(stmt.then_body):
                fallthrough_states.append(branch_state)
        if cond_value is True:
            fallthrough_possible = False
        else:
            failed_conditions.append(stmt.cond)

        for cond, body in stmt.elif_clauses:
            if not fallthrough_possible:
                break
            self._flow_restore(incoming)
            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            self._infer_expr(cond)
            del self._match_narrowing_stack[narrowing_len:]
            self._flow_restore(incoming)
            cond_value = self._const_bool(cond)
            if cond_value is not False:
                self._flow_restore(incoming)
                narrowing_len = len(self._match_narrowing_stack)
                self._push_if_condition_narrowings(failed_conditions, truthy=False)
                self._push_if_isinstance_narrowing(cond, truthy=True)
                try:
                    branch_state = self._infer_flow_body(body)
                finally:
                    del self._match_narrowing_stack[narrowing_len:]
                if self._block_can_fallthrough(body):
                    fallthrough_states.append(branch_state)
            if cond_value is True:
                fallthrough_possible = False
            else:
                failed_conditions.append(cond)

        if stmt.else_body and fallthrough_possible:
            self._flow_restore(incoming)
            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            try:
                branch_state = self._infer_flow_body(stmt.else_body)
            finally:
                del self._match_narrowing_stack[narrowing_len:]
            if self._block_can_fallthrough(stmt.else_body):
                fallthrough_states.append(branch_state)
        elif fallthrough_possible:
            fallthrough_states.append(incoming.clone())

        if fallthrough_states:
            self._flow_restore(self._flow_intersection(fallthrough_states))
        else:
            self._flow_restore(incoming)

    @override
    def _push_if_condition_narrowings(
        self: FlowInferenceContext,
        conditions: Sequence[HirExpression],
        *,
        truthy: bool,
    ) -> None:
        for cond in conditions:
            self._push_if_isinstance_narrowing(cond, truthy=truthy)

    @override
    def _push_if_isinstance_narrowing(
        self: FlowInferenceContext,
        cond: HirExpression,
        *,
        truthy: bool,
    ) -> None:
        snapshot = self._flow_snapshot()
        try:
            narrowing = self._if_isinstance_narrowing(cond, truthy=truthy) or {}
        finally:
            self._flow_restore(snapshot)
        self._match_narrowing_stack.append(narrowing)

    @override
    def _if_isinstance_narrowing(
        self: FlowInferenceContext,
        cond: HirExpression,
        *,
        truthy: bool,
    ) -> dict[str, HirType] | None:
        if isinstance(cond, HirUnaryOp) and cond.op == "not":
            return self._if_isinstance_narrowing(cond.operand, truthy=not truthy)
        if not isinstance(cond, HirIsinstance):
            return None
        key = match_narrowing_key(cond.expr)
        if key is None:
            return None
        subject_type = (
            self._match_narrowed_expr_type(cond.expr) or cond.expr.resolved_type
        )
        narrowed_type = self._isinstance_narrowed_type(
            subject_type, cond.type, truthy=truthy
        )
        if narrowed_type is None:
            return None
        return {key: narrowed_type}

    @override
    def _isinstance_narrowed_type(
        self: FlowInferenceContext,
        subject_type: HirType | None,
        target_type: HirType,
        *,
        truthy: bool = True,
    ) -> HirType | None:
        if subject_type is None:
            return None
        subject_type = self._resolve_type(subject_type)
        target_type = self._resolve_type(target_type)
        if isinstance(subject_type, HirVariantType):
            targets = (
                target_type.members
                if isinstance(target_type, HirUnionType)
                else [target_type]
            )
            matches: list[HirType] = []
            misses: list[HirType] = []
            for member in subject_type.members:
                matched = False
                for target in targets:
                    if self._static_type_matches_isinstance(member, target) is True:
                        matched = True
                        break
                if matched:
                    matches.append(self._resolve_type(member))
                else:
                    misses.append(self._resolve_type(member))
            selected = matches if truthy else misses
            if not matches or len(matches) == len(subject_type.members):
                return None
            if len(selected) == len(subject_type.members):
                return None
            if len(selected) == 1:
                return None if self._is_none_type(selected[0]) else selected[0]
            return HirVariantType(members=selected)
        return None

    @override
    def _infer_predeclared_variant_unions(
        self: FlowInferenceContext,
        stmt: HirStatement,
    ) -> None:
        for decl in self._predeclared_variant_union_decls(stmt):
            if decl.type_annotation is None:
                continue
            decl.type_annotation = self._resolve_type(decl.type_annotation)
            decl.resolved_type = decl.type_annotation

    @override
    def _predeclared_variant_union_decls(
        self: FlowInferenceContext,
        stmt: HirStatement,
    ) -> list[HirVarDecl]:
        decls: list[HirVarDecl] = []
        seen: set[int] = set()
        for decl in stmt.predeclared_variant_union_decls:
            if id(decl) in seen:
                continue
            seen.add(id(decl))
            decls.append(decl)
        return decls
