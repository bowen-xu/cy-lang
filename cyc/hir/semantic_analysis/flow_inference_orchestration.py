"""Flow inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, overload, override

from cyc.hir.nodes import (
    HirBinOp,
    HirClass,
    HirExpression,
    HirFor,
    HirIf,
    HirMatch,
    HirMatchCase,
    HirStatement,
    HirTry,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.semantic_analysis.flow import FlowInferenceMixin
from cyc.hir.semantic_analysis.flow_contract import FlowState

__all__ = ["FlowInferenceAnalyzer", "FlowInferenceHost"]


class FlowInferenceHost(Protocol):
    """Declare the minimal external semantic capabilities required by flow inference."""

    @property
    def flow_inference_assigned(self) -> set[str]:
        """Return the definite-assignment set."""

        ...

    @flow_inference_assigned.setter
    def flow_inference_assigned(self, value: set[str]) -> None:
        """Replace the definite-assignment set."""

        ...

    @property
    def flow_inference_classes(self) -> dict[str, HirClass]:
        """Return the class index."""

        ...

    @flow_inference_classes.setter
    def flow_inference_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index."""

        ...

    @property
    def flow_inference_deleted_refs(self) -> set[str]:
        """Return the deleted ref set."""

        ...

    @flow_inference_deleted_refs.setter
    def flow_inference_deleted_refs(self, value: set[str]) -> None:
        """Replace the deleted ref set."""

        ...

    @property
    def flow_inference_local_constructor_receivers(self) -> set[str]:
        """Return the local-constructor destructor receiver set."""

        ...

    @flow_inference_local_constructor_receivers.setter
    def flow_inference_local_constructor_receivers(self, value: set[str]) -> None:
        """Replace the local-constructor destructor receiver set."""

        ...

    @property
    def flow_inference_self_ref_receivers(self) -> set[str]:
        """Return the self-ref destructor receiver set."""

        ...

    @flow_inference_self_ref_receivers.setter
    def flow_inference_self_ref_receivers(self, value: set[str]) -> None:
        """Replace the self-ref destructor receiver set."""

        ...

    @property
    def flow_inference_except_depth(self) -> int:
        """Return the except nesting depth."""

        ...

    @flow_inference_except_depth.setter
    def flow_inference_except_depth(self, value: int) -> None:
        """Replace the except nesting depth."""

        ...

    @property
    def flow_inference_match_narrowing_stack(self) -> list[dict[str, HirType]]:
        """Return the match narrowing stack."""

        ...

    @flow_inference_match_narrowing_stack.setter
    def flow_inference_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """Replace the match narrowing stack."""

        ...

    def flow_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error exception class."""

        ...

    def flow_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignment compatibility."""

        ...

    def flow_inference_binop_type(self, expr: HirBinOp) -> HirType:
        """Return the binary expression type."""

        ...

    def flow_inference_destructor_bound_names_in_match_case(
        self, case: HirMatchCase
    ) -> set[str]:
        """Return the destructuring binding names for a match case."""

        ...

    def flow_inference_class_interface_target_has_surface(
        self, interface_type: HirType
    ) -> bool:
        """Return whether the class interface has a checkable surface."""

        ...

    def flow_inference_class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        """Return whether the class satisfies the class interface."""

        ...

    def flow_inference_class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """Return whether the class satisfies the protocol."""

        ...

    def flow_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer an expression."""

        ...

    def flow_inference_infer_for_stmt(self, stmt: HirFor) -> None:
        """Infer a for statement body."""

        ...

    def flow_inference_infer_stmt(self, stmt: HirStatement) -> None:
        """Infer a statement."""

        ...

    def flow_inference_is_class_interface_type(
        self, typ: HirType | None
    ) -> bool:
        """Return whether the type is a class interface."""

        ...

    def flow_inference_is_exception_class_name(self, name: str) -> bool:
        """Return whether the name is an exception class."""

        ...

    def flow_inference_is_none_type(self, typ: HirType) -> bool:
        """Return whether the type is None."""

        ...

    def flow_inference_is_protocol_type(self, typ: HirType) -> bool:
        """Return whether the type is a protocol."""

        ...

    def flow_inference_is_subclass(self, cls_name: str, base_name: str) -> bool:
        """Return whether the class is a subclass of the given base class."""

        ...

    def flow_inference_mark_match_pattern_bindings_assigned(
        self, case: HirMatchCase
    ) -> None:
        """Register match pattern bindings."""

        ...

    def flow_inference_match_can_fallthrough(self, stmt: HirMatch) -> bool:
        """Return whether the match may fallthrough."""

        ...

    def flow_inference_match_case_is_statically_unreachable(
        self, stmt: HirMatch, *, case: HirMatchCase
    ) -> bool:
        """Return whether the match case is statically unreachable."""

        ...

    def flow_inference_match_case_narrowed_type(
        self, stmt: HirMatch, *, case: HirMatchCase
    ) -> HirType | None:
        """Return the narrowed type for a match case."""

        ...

    def flow_inference_match_narrowed_expr_type(
        self, expr: HirExpression
    ) -> HirType | None:
        """Return the match narrowing type for an expression."""

        ...

    def flow_inference_push_match_case_narrowing(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> None:
        """Push match case narrowing."""

        ...

    def flow_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve types used by flow."""

        ...


class FlowInferenceAnalyzer(FlowInferenceMixin):
    """Closure owning flow state, branch, loop, and try-branch inference responsibilities."""

    _host: FlowInferenceHost
    _type_error_cls: type[Exception]

    def __init__(self, host: FlowInferenceHost) -> None:
        self._host = host
        self._type_error_cls = host.flow_inference_type_error_cls()

    @property
    @override
    def _assigned(self) -> set[str]:
        return self._host.flow_inference_assigned

    @_assigned.setter
    def _assigned(self, value: set[str]) -> None:
        self._host.flow_inference_assigned = value

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._host.flow_inference_classes

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._host.flow_inference_classes = value

    @property
    @override
    def _deleted_refs(self) -> set[str]:
        return self._host.flow_inference_deleted_refs

    @_deleted_refs.setter
    def _deleted_refs(self, value: set[str]) -> None:
        self._host.flow_inference_deleted_refs = value

    @property
    @override
    def _destructor_local_constructor_receivers(self) -> set[str]:
        return self._host.flow_inference_local_constructor_receivers

    @_destructor_local_constructor_receivers.setter
    def _destructor_local_constructor_receivers(self, value: set[str]) -> None:
        self._host.flow_inference_local_constructor_receivers = value

    @property
    @override
    def _destructor_self_ref_receivers(self) -> set[str]:
        return self._host.flow_inference_self_ref_receivers

    @_destructor_self_ref_receivers.setter
    def _destructor_self_ref_receivers(self, value: set[str]) -> None:
        self._host.flow_inference_self_ref_receivers = value

    @property
    @override
    def _except_depth(self) -> int:
        return self._host.flow_inference_except_depth

    @_except_depth.setter
    def _except_depth(self, value: int) -> None:
        self._host.flow_inference_except_depth = value

    @property
    @override
    def _match_narrowing_stack(self) -> list[dict[str, HirType]]:
        return self._host.flow_inference_match_narrowing_stack

    @_match_narrowing_stack.setter
    def _match_narrowing_stack(self, value: list[dict[str, HirType]]) -> None:
        self._host.flow_inference_match_narrowing_stack = value

    @override
    def _check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        self._host.flow_inference_check_assignable(declared, inferred)

    @override
    def _binop_type(self, expr: HirBinOp) -> HirType:
        return self._host.flow_inference_binop_type(expr)

    @override
    def _destructor_bound_names_in_match_case(self, case: HirMatchCase) -> set[str]:
        return self._host.flow_inference_destructor_bound_names_in_match_case(case)

    @override
    def _class_interface_target_has_surface(self, interface_type: HirType) -> bool:
        return self._host.flow_inference_class_interface_target_has_surface(interface_type)

    @override
    def _class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        return self._host.flow_inference_class_satisfies_class_interface(
            actual_type, interface_type
        )

    @override
    def _class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        return self._host.flow_inference_class_satisfies_protocol(
            cls_type, protocol_type
        )

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.flow_inference_infer_expr(expr)

    @override
    def _infer_for_stmt(self, stmt: HirFor) -> None:
        self._host.flow_inference_infer_for_stmt(stmt)

    @override
    def _infer_stmt(self, stmt: HirStatement) -> None:
        self._host.flow_inference_infer_stmt(stmt)

    @override
    def _is_class_interface_type(self, typ: HirType | None) -> bool:
        return self._host.flow_inference_is_class_interface_type(typ)

    @override
    def _is_exception_class_name(self, cls_name: str) -> bool:
        return self._host.flow_inference_is_exception_class_name(cls_name)

    @override
    def _is_none_type(self, typ: HirType) -> bool:
        return self._host.flow_inference_is_none_type(typ)

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        return self._host.flow_inference_is_protocol_type(typ)

    @override
    def _is_subclass(self, cls_name: str, base_name: str) -> bool:
        return self._host.flow_inference_is_subclass(cls_name, base_name)

    @override
    def _mark_match_pattern_bindings_assigned(self, case: HirMatchCase) -> None:
        self._host.flow_inference_mark_match_pattern_bindings_assigned(case)

    @override
    def _match_can_fallthrough(self, stmt: HirMatch) -> bool:
        return self._host.flow_inference_match_can_fallthrough(stmt)

    @override
    def _match_case_is_statically_unreachable(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> bool:
        return self._host.flow_inference_match_case_is_statically_unreachable(
            stmt, case=case
        )

    @override
    def _match_case_narrowed_type(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> HirType | None:
        return self._host.flow_inference_match_case_narrowed_type(stmt, case=case)

    @override
    def _match_narrowed_expr_type(self, expr: HirExpression) -> HirType | None:
        return self._host.flow_inference_match_narrowed_expr_type(expr)

    @override
    def _push_match_case_narrowing(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> None:
        self._host.flow_inference_push_match_case_narrowing(stmt, case)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.flow_inference_resolve_type(typ)

    def infer_stmt(self, stmt: HirStatement) -> None:
        """Infer statement flow."""

        self._infer_stmt(stmt)

    def infer_for_stmt_flow(self, stmt: HirFor) -> None:
        """Infer control-flow state for a for statement."""

        self._infer_for_stmt_flow(stmt)

    def infer_if_stmt(self, stmt: HirIf) -> None:
        """Infer control-flow state for an if statement."""

        self._infer_if_stmt(stmt)

    def infer_try_stmt(self, stmt: HirTry) -> None:
        """Infer control-flow state for a try statement."""

        self._infer_try_stmt(stmt)

    def infer_while_stmt(self, stmt: HirWhile) -> None:
        """Infer control-flow state for a while statement."""

        self._infer_while_stmt(stmt)

    def infer_flow_body(self, body: list[HirStatement]) -> FlowState:
        """Infer a flow body and return its state snapshot."""

        return self._infer_flow_body(body)

    def flow_snapshot(self) -> FlowState:
        """Save the current flow state."""

        return self._flow_snapshot()

    def flow_restore(self, snapshot: FlowState) -> None:
        """Restore the flow state."""

        self._flow_restore(snapshot)

    def flow_intersection(self, snapshots: Sequence[FlowState]) -> FlowState:
        """Merge multiple flow states."""

        return self._flow_intersection(snapshots)

    def block_can_fallthrough(self, body: list[HirStatement]) -> bool:
        """Return whether a statement block may continue executing sequentially."""

        return self._block_can_fallthrough(body)

    def stmt_stops_current_flow(self, stmt: HirStatement) -> bool:
        """Return whether a statement terminates the current control flow."""

        return self._stmt_stops_current_flow(stmt)

    def infer_predeclared_variant_unions(self, stmt: HirStatement) -> None:
        """Resolve the variant union predeclared by a statement."""

        self._infer_predeclared_variant_unions(stmt)

    def isinstance_narrowed_type(
        self,
        subject_type: HirType | None,
        target_type: HirType,
        *,
        truthy: bool = True,
    ) -> HirType | None:
        """Compute the narrowed type under an isinstance condition."""

        return self._isinstance_narrowed_type(
            subject_type, target_type, truthy=truthy
        )

    def check_except_exception_type(self, exc_type: str) -> None:
        """Validate whether an except type is an exception type."""

        self._check_except_exception_type(exc_type)

    def except_binding_inferred_type(
        self, exc_type: str, except_decl: HirVarDecl
    ) -> HirType:
        """Infer the type bound by an except clause."""

        return self._except_binding_inferred_type(exc_type, except_decl)

    def try_can_fallthrough(self, stmt: HirTry) -> bool:
        """Return whether a try statement may fall through."""

        return self._try_can_fallthrough(stmt)
