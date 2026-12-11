"""State model and host capability contracts for HIR control-flow inference."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, overload

from cyc.hir.declaration_nodes import HirClass
from cyc.hir.expression_nodes import HirBinOp, HirExpression
from cyc.hir.statement_nodes import (
    HirFor,
    HirIf,
    HirMatch,
    HirMatchCase,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.type_nodes import HirType, HirUnresolvedType

__all__: list[str] = ["FlowInferenceContext", "FlowState"]


@dataclass(slots=True)
class FlowState:
    """Store definite-assignment, deletion, and destructor receiver state at a control-flow point."""

    assigned: set[str]
    deleted_refs: set[str]
    local_constructor_receivers: set[str]
    self_ref_receivers: set[str]

    @classmethod
    def empty(cls: type[FlowState]) -> FlowState:
        """Create a control-flow state with no known facts."""
        return cls(set(), set(), set(), set())

    def clone(self: FlowState) -> FlowState:
        """Return a copy of the snapshot that shares no mutable collections with the original."""
        return FlowState(
            set(self.assigned),
            set(self.deleted_refs),
            set(self.local_constructor_receivers),
            set(self.self_ref_receivers),
        )

    @classmethod
    def intersection(
        cls: type[FlowState],
        states: Sequence[FlowState],
    ) -> FlowState:
        """Compute control-flow facts that hold across all reachable branches."""
        if not states:
            return cls.empty()
        result = states[0].clone()
        for state in states[1:]:
            result.assigned.intersection_update(state.assigned)
            result.deleted_refs.intersection_update(state.deleted_refs)
            result.local_constructor_receivers.intersection_update(
                state.local_constructor_receivers
            )
            result.self_ref_receivers.intersection_update(state.self_ref_receivers)
        return result


class FlowInferenceContext(Protocol):
    """Declare strongly typed capabilities consumed by flow fragments from the semantic inference host."""

    @property
    def _assigned(self) -> set[str]: ...
    @_assigned.setter
    def _assigned(self, value: set[str]) -> None: ...
    @property
    def _classes(self) -> dict[str, HirClass]: ...
    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None: ...
    @property
    def _deleted_refs(self) -> set[str]: ...
    @_deleted_refs.setter
    def _deleted_refs(self, value: set[str]) -> None: ...
    @property
    def _destructor_local_constructor_receivers(self) -> set[str]: ...
    @_destructor_local_constructor_receivers.setter
    def _destructor_local_constructor_receivers(self, value: set[str]) -> None: ...
    @property
    def _destructor_self_ref_receivers(self) -> set[str]: ...
    @_destructor_self_ref_receivers.setter
    def _destructor_self_ref_receivers(self, value: set[str]) -> None: ...
    @property
    def _except_depth(self) -> int: ...
    @_except_depth.setter
    def _except_depth(self, value: int) -> None: ...
    @property
    def _match_narrowing_stack(self) -> list[dict[str, HirType]]: ...
    @_match_narrowing_stack.setter
    def _match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None: ...
    _type_error_cls: type[Exception] = Exception

    def _block_can_fallthrough(
        self: FlowInferenceContext,
        body: list[HirStatement],
    ) -> bool: ...

    def _binop_type(
        self: FlowInferenceContext,
        expr: HirBinOp,
    ) -> HirType: ...

    def _check_assignable(
        self: FlowInferenceContext,
        declared: HirType,
        inferred: HirType,
    ) -> None: ...

    def _check_except_exception_type(
        self: FlowInferenceContext,
        exc_type: str,
    ) -> None: ...

    def _class_interface_target_has_surface(
        self: FlowInferenceContext,
        interface_type: HirType,
    ) -> bool: ...

    def _class_satisfies_class_interface(
        self: FlowInferenceContext,
        actual_type: HirType,
        interface_type: HirType,
    ) -> bool | None: ...

    def _class_satisfies_protocol(
        self: FlowInferenceContext,
        cls_type: HirUnresolvedType,
        protocol_type: HirType,
    ) -> bool: ...

    def _collect_break_states_in_block(
        self: FlowInferenceContext,
        body: list[HirStatement],
    ) -> list[FlowState]: ...

    def _collect_break_states_in_if(
        self: FlowInferenceContext,
        stmt: HirIf,
        incoming: FlowState,
    ) -> tuple[list[FlowState], FlowState | None]: ...

    def _collect_break_states_in_match(
        self: FlowInferenceContext,
        stmt: HirMatch,
        incoming: FlowState,
    ) -> tuple[list[FlowState], FlowState | None]: ...

    def _collect_break_states_in_try(
        self: FlowInferenceContext,
        stmt: HirTry,
        incoming: FlowState,
    ) -> tuple[list[FlowState], FlowState | None]: ...

    def _const_bool(
        self: FlowInferenceContext,
        expr: HirExpression,
    ) -> bool | None: ...

    def _except_binding_inferred_type(
        self: FlowInferenceContext,
        exc_type: str,
        except_decl: HirVarDecl,
    ) -> HirType: ...

    def _flow_intersection(
        self: FlowInferenceContext,
        snapshots: Sequence[FlowState],
    ) -> FlowState: ...

    def _flow_restore(
        self: FlowInferenceContext,
        snapshot: FlowState,
    ) -> None: ...

    def _flow_snapshot(self: FlowInferenceContext) -> FlowState: ...

    def _destructor_bound_names_in_match_case(
        self: FlowInferenceContext,
        case: HirMatchCase,
    ) -> set[str]: ...

    def _if_can_fallthrough(
        self: FlowInferenceContext,
        stmt: HirIf,
    ) -> bool: ...

    def _if_has_implicit_fallthrough(
        self: FlowInferenceContext,
        stmt: HirIf,
    ) -> bool: ...

    def _if_isinstance_narrowing(
        self: FlowInferenceContext,
        cond: HirExpression,
        *,
        truthy: bool,
    ) -> dict[str, HirType] | None: ...

    def _infer_expr(
        self: FlowInferenceContext,
        expr: HirExpression,
    ) -> None: ...

    def _infer_flow_body(
        self: FlowInferenceContext,
        body: list[HirStatement],
    ) -> FlowState: ...

    def _infer_for_stmt_flow(
        self: FlowInferenceContext,
        stmt: HirFor,
    ) -> None: ...

    def _infer_for_stmt(
        self: FlowInferenceContext,
        stmt: HirFor,
    ) -> None: ...

    def _infer_if_stmt(
        self: FlowInferenceContext,
        stmt: HirIf,
    ) -> None: ...

    def _infer_predeclared_variant_unions(
        self: FlowInferenceContext,
        stmt: HirStatement,
    ) -> None: ...

    def _infer_stmt(
        self: FlowInferenceContext,
        stmt: HirStatement,
    ) -> None: ...

    def _infer_try_stmt(
        self: FlowInferenceContext,
        stmt: HirTry,
    ) -> None: ...

    def _infer_while_stmt(
        self: FlowInferenceContext,
        stmt: HirWhile,
    ) -> None: ...

    def _is_class_interface_type(
        self: FlowInferenceContext,
        typ: HirType | None,
    ) -> bool: ...

    def _is_dynamic_isinstance_subject_type(
        self: FlowInferenceContext,
        typ: HirType,
    ) -> bool: ...

    def _is_exception_class_name(
        self: FlowInferenceContext,
        cls_name: str,
    ) -> bool: ...

    def _is_none_type(self: FlowInferenceContext, typ: HirType) -> bool: ...

    def _is_protocol_type(self: FlowInferenceContext, typ: HirType) -> bool: ...

    def _is_subclass(
        self: FlowInferenceContext,
        cls_name: str,
        base_name: str,
    ) -> bool: ...

    def _isinstance_narrowed_type(
        self: FlowInferenceContext,
        subject_type: HirType | None,
        target_type: HirType,
        *,
        truthy: bool = True,
    ) -> HirType | None: ...

    def _mark_match_pattern_bindings_assigned(
        self: FlowInferenceContext,
        case: HirMatchCase,
    ) -> None: ...

    def _match_can_fallthrough(
        self: FlowInferenceContext,
        stmt: HirMatch,
    ) -> bool: ...

    def _match_case_is_statically_unreachable(
        self: FlowInferenceContext,
        stmt: HirMatch,
        case: HirMatchCase,
    ) -> bool: ...

    def _match_case_narrowed_type(
        self: FlowInferenceContext,
        stmt: HirMatch,
        case: HirMatchCase,
    ) -> HirType | None: ...

    def _match_narrowed_expr_type(
        self: FlowInferenceContext,
        expr: HirExpression,
    ) -> HirType | None: ...

    def _predeclared_variant_union_decls(
        self: FlowInferenceContext,
        stmt: HirStatement,
    ) -> list[HirVarDecl]: ...

    def _push_if_condition_narrowings(
        self: FlowInferenceContext,
        conditions: Sequence[HirExpression],
        *,
        truthy: bool,
    ) -> None: ...

    def _push_if_isinstance_narrowing(
        self: FlowInferenceContext,
        cond: HirExpression,
        *,
        truthy: bool,
    ) -> None: ...

    def _push_match_case_narrowing(
        self: FlowInferenceContext,
        stmt: HirMatch,
        case: HirMatchCase,
    ) -> None: ...

    def _reachable_if_branch_specs(
        self: FlowInferenceContext,
        stmt: HirIf,
    ) -> list[list[HirStatement]]: ...

    @overload
    def _resolve_type(self: FlowInferenceContext, typ: HirType) -> HirType: ...
    @overload
    def _resolve_type(self: FlowInferenceContext, typ: None) -> None: ...
    def _resolve_type(
        self: FlowInferenceContext, typ: HirType | None
    ) -> HirType | None:
        raise NotImplementedError

    def _static_isinstance_bool(
        self: FlowInferenceContext,
        expr: HirExpression,
    ) -> bool | None: ...

    def _static_type_matches_isinstance(
        self: FlowInferenceContext,
        subject_type: HirType,
        target_type: HirType,
    ) -> bool | None: ...

    def _stmt_stops_current_flow(
        self: FlowInferenceContext,
        stmt: HirStatement,
    ) -> bool: ...

    def _try_can_fallthrough(
        self: FlowInferenceContext,
        stmt: HirTry,
    ) -> bool: ...

    def _while_true_break_states(
        self: FlowInferenceContext,
        body: list[HirStatement],
        incoming: FlowState,
    ) -> list[FlowState]: ...

    def _while_can_fallthrough(
        self: FlowInferenceContext,
        stmt: HirWhile,
    ) -> bool: ...
