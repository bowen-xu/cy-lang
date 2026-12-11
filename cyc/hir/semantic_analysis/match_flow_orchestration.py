"""Match-flow inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Protocol, overload, override

from cyc.hir.nodes import (
    HirBinOp,
    HirClass,
    HirExpression,
    HirMatch,
    HirMatchCase,
    HirStatement,
    HirType,
)
from cyc.hir.semantic_analysis.match_flow import MatchFlowInferenceMixin

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.flow_contract import FlowState

__all__ = ["MatchFlowInferenceAnalyzer", "MatchFlowInferenceHost"]


class MatchFlowInferenceHost(Protocol):
    """Declare the minimal external semantic capabilities required by match-flow inference."""

    def match_inference_assigned(self) -> set[str]:
        """Return the definitely-assigned set for match inference."""
        ...

    def match_inference_replace_assigned(self, value: set[str]) -> None:
        """Replace the definitely-assigned set for match inference."""
        ...

    def match_inference_destructor_local_receivers(self) -> set[str]:
        """Return the local destruction receiver set."""
        ...

    def match_inference_replace_destructor_local_receivers(
        self, value: set[str]
    ) -> None:
        """Replace the local destruction receiver set."""
        ...

    def match_inference_destructor_self_receivers(self) -> set[str]:
        """Return the self-ref destruction receiver set."""
        ...

    def match_inference_replace_destructor_self_receivers(
        self, value: set[str]
    ) -> None:
        """Replace the self-ref destructor receiver set."""
        ...

    def match_inference_narrowing_stack(self) -> list[dict[str, HirType]]:
        """Return the match narrowing stack."""
        ...

    def match_inference_replace_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """Replace the match narrowing stack."""
        ...

    def match_inference_classes(self) -> dict[str, HirClass]:
        """Return the class index used by match patterns."""
        ...

    def match_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index used by match patterns."""
        ...

    def match_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error class for match inference."""
        ...

    def match_inference_binop_type(self, expr: HirBinOp) -> HirType:
        """Infer the binary expression of a match guard."""
        ...

    def match_inference_block_can_fallthrough(
        self, body: list[HirStatement]
    ) -> bool:
        """Determine whether a match branch can fall through."""
        ...

    def match_inference_destructor_bound_names(
        self, case: HirMatchCase
    ) -> set[str]:
        """Return the destructor binding names for a match case."""
        ...

    def match_inference_flow_intersection(
        self, snapshots: Sequence[FlowState]
    ) -> FlowState:
        """Merge match branch flow snapshots."""
        ...

    def match_inference_flow_restore(self, snapshot: FlowState) -> None:
        """Restore a match branch flow snapshot."""
        ...

    def match_inference_flow_snapshot(self) -> FlowState:
        """Save a match branch flow snapshot."""
        ...

    def match_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer a match expression."""
        ...

    def match_inference_infer_flow_body(
        self, body: list[HirStatement]
    ) -> FlowState:
        """Infer the flow state of a match branch body."""
        ...

    def match_inference_infer_predeclared_variant_unions(
        self, stmt: HirMatch
    ) -> None:
        """Predeclare variant unions in a match."""
        ...

    def match_inference_is_subclass(self, cls_name: str, base_name: str) -> bool:
        """Determine whether a class is a nominal subclass."""
        ...

    def match_inference_isinstance_narrowed_type(
        self,
        subject_type: HirType | None,
        target_type: HirType,
        *,
        truthy: bool = True,
    ) -> HirType | None:
        """Perform isinstance narrowing."""
        ...

    def match_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability of a match binding."""
        ...

    def match_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a match pattern type."""
        ...


class MatchFlowInferenceAnalyzer(MatchFlowInferenceMixin):
    """Responsibility closure owning match pattern, narrowing, and branch flow inference."""

    _host: MatchFlowInferenceHost
    _type_error_cls: type[Exception]

    def __init__(self, host: MatchFlowInferenceHost) -> None:
        self._host = host
        self._type_error_cls = host.match_inference_type_error_cls()

    @property
    @override
    def _assigned(self) -> set[str]:
        return self._host.match_inference_assigned()

    @_assigned.setter
    def _assigned(self, value: set[str]) -> None:
        self._host.match_inference_replace_assigned(value)

    @property
    @override
    def _destructor_local_constructor_receivers(self) -> set[str]:
        return self._host.match_inference_destructor_local_receivers()

    @_destructor_local_constructor_receivers.setter
    def _destructor_local_constructor_receivers(self, value: set[str]) -> None:
        self._host.match_inference_replace_destructor_local_receivers(value)

    @property
    @override
    def _destructor_self_ref_receivers(self) -> set[str]:
        return self._host.match_inference_destructor_self_receivers()

    @_destructor_self_ref_receivers.setter
    def _destructor_self_ref_receivers(self, value: set[str]) -> None:
        self._host.match_inference_replace_destructor_self_receivers(value)

    @property
    @override
    def _match_narrowing_stack(self) -> list[dict[str, HirType]]:
        return self._host.match_inference_narrowing_stack()

    @_match_narrowing_stack.setter
    def _match_narrowing_stack(self, value: list[dict[str, HirType]]) -> None:
        self._host.match_inference_replace_narrowing_stack(value)

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._host.match_inference_classes()

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._host.match_inference_replace_classes(value)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.match_inference_resolve_type(typ)

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.match_inference_check_assignable(declared, inferred)

    @override
    def _binop_type(self, expr: HirBinOp) -> HirType:
        return self._host.match_inference_binop_type(expr)

    @override
    def _block_can_fallthrough(self, body: list[HirStatement]) -> bool:
        return self._host.match_inference_block_can_fallthrough(body)

    @override
    def _destructor_bound_names_in_match_case(self, case: HirMatchCase) -> set[str]:
        return self._host.match_inference_destructor_bound_names(case)

    @override
    def _flow_intersection(self, snapshots: Sequence[FlowState]) -> FlowState:
        return self._host.match_inference_flow_intersection(snapshots)

    @override
    def _flow_restore(self, snapshot: FlowState) -> None:
        self._host.match_inference_flow_restore(snapshot)

    @override
    def _flow_snapshot(self) -> FlowState:
        return self._host.match_inference_flow_snapshot()

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.match_inference_infer_expr(expr)

    @override
    def _infer_flow_body(self, body: list[HirStatement]) -> FlowState:
        return self._host.match_inference_infer_flow_body(body)

    @override
    def _infer_predeclared_variant_unions(self, stmt: HirMatch) -> None:
        self._host.match_inference_infer_predeclared_variant_unions(stmt)

    @override
    def _is_subclass(self, cls_name: str, base_name: str) -> bool:
        return self._host.match_inference_is_subclass(cls_name, base_name)

    @override
    def _isinstance_narrowed_type(
        self,
        subject_type: HirType | None,
        target_type: HirType,
        *,
        truthy: bool = True,
    ) -> HirType | None:
        return self._host.match_inference_isinstance_narrowed_type(
            subject_type, target_type, truthy=truthy
        )

    def infer_match_stmt(self, stmt: HirMatch) -> None:
        """Infer a match statement."""

        self._infer_match_stmt(stmt)

    def class_field_types(self, class_name: str) -> dict[str, HirType]:
        """Return field types used by a match class pattern."""

        return self._class_field_types(class_name)

    def match_case_is_statically_unreachable(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> bool:
        """Determine whether a match case is statically unreachable."""

        return self._match_case_is_statically_unreachable(stmt, case)

    def match_can_fallthrough(self, stmt: HirMatch) -> bool:
        """Determine whether a match can fall through."""

        return self._match_can_fallthrough(stmt)

    def push_match_case_narrowing(self, stmt: HirMatch, case: HirMatchCase) -> None:
        """Push match case narrowing."""

        self._push_match_case_narrowing(stmt, case)

    def match_case_narrowed_type(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> HirType | None:
        """Return the match case narrowing type."""

        return self._match_case_narrowed_type(stmt, case)

    def mark_match_pattern_bindings_assigned(self, case: HirMatchCase) -> None:
        """Register match pattern bindings."""

        self._mark_match_pattern_bindings_assigned(case)

    def destructor_bound_names_in_match_case(self, case: HirMatchCase) -> set[str]:
        """Return binding names in a match case tracked by destructor analysis."""

        return self._destructor_bound_names_in_match_case(case)
