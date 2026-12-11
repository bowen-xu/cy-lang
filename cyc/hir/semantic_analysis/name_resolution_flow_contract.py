"""Shared host capability contract for name-resolution control-flow responsibilities."""

from __future__ import annotations

from typing import Protocol

from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirFunction,
    HirIf,
    HirLiteral,
    HirMatch,
    HirNode,
    HirPrimitiveType,
    HirProtocol,
    HirProtocolMethod,
    HirScope,
    HirStatement,
    HirTry,
    HirType,
)

__all__: list[str] = ["FlowNameResolutionContext"]


class FlowNameResolutionContext(Protocol):
    """Declare capabilities consumed from the composed host by control-flow name-resolution responsibilities."""

    @property
    def _classes(self) -> dict[str, HirClass]: ...
    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None: ...

    @property
    def _current_scope(self) -> HirScope: ...
    @_current_scope.setter
    def _current_scope(self, value: HirScope) -> None: ...

    @property
    def _protocols(self) -> dict[str, HirProtocol]: ...
    @_protocols.setter
    def _protocols(self, value: dict[str, HirProtocol]) -> None: ...

    def _block_has_break_to_current_loop(
        self: FlowNameResolutionContext,
        body: list[HirStatement],
    ) -> bool: ...

    def _check_branch_outer_read_local_write_ambiguity(
        self: FlowNameResolutionContext,
        branch_bodies: list[list[HirStatement]],
    ) -> None: ...

    def _check_if_outer_read_local_write_ambiguity(
        self: FlowNameResolutionContext,
        stmt: HirIf,
    ) -> None: ...

    def _check_implicit_local_write_after_outer_read(
        self: FlowNameResolutionContext,
        name: str,
    ) -> None: ...

    def _check_try_outer_read_local_write_ambiguity(
        self: FlowNameResolutionContext,
        stmt: HirTry,
    ) -> None: ...

    def _collect_implicit_local_writes(
        self: FlowNameResolutionContext,
        node: HirNode,
        writes: set[str],
    ) -> None: ...

    def _collect_implicit_local_writes_from_target(
        self: FlowNameResolutionContext,
        target: HirExpression,
        writes: set[str],
    ) -> None: ...

    def _collect_outer_reads(
        self: FlowNameResolutionContext,
        node: HirNode,
        reads: set[str],
    ) -> None: ...

    def _collect_outer_reads_from_assignment_target(
        self: FlowNameResolutionContext,
        target: HirExpression,
        reads: set[str],
    ) -> None: ...

    def _const_bool(
        self: FlowNameResolutionContext,
        expr: HirExpression,
    ) -> bool | None: ...

    def _if_variant_union_has_implicit_fallthrough(
        self: FlowNameResolutionContext,
        stmt: HirIf,
    ) -> bool: ...

    def _implicit_local_writes_in_branch(
        self: FlowNameResolutionContext,
        body: list[HirStatement],
    ) -> set[str]: ...

    def _is_outer_binding_name(
        self: FlowNameResolutionContext,
        name: str,
    ) -> bool: ...

    def _is_static_class_interface_simple(
        self: FlowNameResolutionContext,
        cls: HirClass,
        seen: set[str],
    ) -> bool: ...

    def _is_static_protocol_simple(
        self: FlowNameResolutionContext,
        protocol: HirProtocol,
        seen: set[str],
    ) -> bool: ...

    def _is_static_subclass(
        self: FlowNameResolutionContext,
        cls_name: str,
        base_name: str,
    ) -> bool: ...

    def _literal_type(
        self: FlowNameResolutionContext,
        expr: HirLiteral,
    ) -> HirPrimitiveType: ...

    def _merge_outer_read_marker(
        self: FlowNameResolutionContext,
        reads: set[str],
    ) -> None: ...

    def _name_error(
        self: FlowNameResolutionContext,
        message: str,
    ) -> Exception: ...

    def _name_resolution_block_can_fallthrough(
        self: FlowNameResolutionContext,
        body: list[HirStatement],
    ) -> bool: ...

    def _name_resolution_match_can_fallthrough(
        self: FlowNameResolutionContext,
        stmt: HirMatch,
    ) -> bool: ...

    def _name_resolution_stmt_stops_current_flow(
        self: FlowNameResolutionContext,
        stmt: HirStatement,
    ) -> bool: ...

    def _name_resolution_try_can_fallthrough(
        self: FlowNameResolutionContext,
        stmt: HirTry,
    ) -> bool: ...

    def _outer_read_marker(self: FlowNameResolutionContext) -> set[str]: ...

    def _outer_reads_in_branch(
        self: FlowNameResolutionContext,
        body: list[HirStatement],
    ) -> set[str]: ...

    def _primitive_type_for_name(
        self: FlowNameResolutionContext,
        name: str,
    ) -> HirPrimitiveType | None: ...

    def _reachable_if_branch_bodies(
        self: FlowNameResolutionContext,
        stmt: HirIf,
    ) -> list[list[HirStatement]]: ...

    def _record_outer_read_before_local_write(
        self: FlowNameResolutionContext,
        name: str,
    ) -> None: ...

    def _set_outer_read_marker(
        self: FlowNameResolutionContext,
        reads: set[str],
    ) -> None: ...

    def _static_class_has_interface_surface(
        self: FlowNameResolutionContext,
        cls: HirClass,
        seen: set[str],
    ) -> bool: ...

    def _static_class_has_method(
        self: FlowNameResolutionContext,
        cls: HirClass,
        method_name: str,
        seen: set[str],
    ) -> bool: ...

    def _static_class_interface_methods(
        self: FlowNameResolutionContext,
        cls: HirClass,
        seen: set[str],
    ) -> list[HirFunction]: ...

    def _static_class_satisfies_class_interface(
        self: FlowNameResolutionContext,
        cls_name: str,
        interface_name: str,
    ) -> bool | None: ...

    def _static_class_satisfies_protocol(
        self: FlowNameResolutionContext,
        cls_name: str,
        protocol_name: str,
    ) -> bool | None: ...

    def _static_condition_bool(
        self: FlowNameResolutionContext,
        expr: HirExpression,
    ) -> bool | None: ...

    def _static_expr_type(
        self: FlowNameResolutionContext,
        expr: HirExpression,
    ) -> HirType | None: ...

    def _static_isinstance_bool(
        self: FlowNameResolutionContext,
        expr: HirExpression,
    ) -> bool | None: ...

    def _static_protocol_methods(
        self: FlowNameResolutionContext,
        protocol: HirProtocol,
        seen: set[str],
    ) -> list[HirProtocolMethod]: ...

    def _static_type_annotation(
        self: FlowNameResolutionContext,
        typ: HirType,
    ) -> HirType | None: ...

    def _static_type_matches_isinstance(
        self: FlowNameResolutionContext,
        subject_type: HirType,
        target_type: HirType,
    ) -> bool | None: ...
