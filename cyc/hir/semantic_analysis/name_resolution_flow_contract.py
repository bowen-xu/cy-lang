"""名称解析控制流职责共享的宿主能力契约。"""

from __future__ import annotations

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


class FlowNameResolutionContext:
    """声明控制流名称解析职责从组合宿主消费的能力。"""

    @property
    def _classes(self) -> dict[str, HirClass]: ...
    @_classes.setter
    def _classes(self, _value: dict[str, HirClass]) -> None: ...

    @property
    def _current_scope(self) -> HirScope: ...
    @_current_scope.setter
    def _current_scope(self, _value: HirScope) -> None: ...

    @property
    def _protocols(self) -> dict[str, HirProtocol]: ...
    @_protocols.setter
    def _protocols(self, _value: dict[str, HirProtocol]) -> None: ...

    def _block_has_break_to_current_loop(
        self: FlowNameResolutionContext,
        _body: list[HirStatement],
    ) -> bool: ...

    def _check_branch_outer_read_local_write_ambiguity(
        self: FlowNameResolutionContext,
        _branch_bodies: list[list[HirStatement]],
    ) -> None: ...

    def _check_if_outer_read_local_write_ambiguity(
        self: FlowNameResolutionContext,
        _stmt: HirIf,
    ) -> None: ...

    def _check_implicit_local_write_after_outer_read(
        self: FlowNameResolutionContext,
        _name: str,
    ) -> None: ...

    def _check_try_outer_read_local_write_ambiguity(
        self: FlowNameResolutionContext,
        _stmt: HirTry,
    ) -> None: ...

    def _collect_implicit_local_writes(
        self: FlowNameResolutionContext,
        _node: HirNode,
        _writes: set[str],
    ) -> None: ...

    def _collect_implicit_local_writes_from_target(
        self: FlowNameResolutionContext,
        _target: HirExpression,
        _writes: set[str],
    ) -> None: ...

    def _collect_outer_reads(
        self: FlowNameResolutionContext,
        _node: HirNode,
        _reads: set[str],
    ) -> None: ...

    def _collect_outer_reads_from_assignment_target(
        self: FlowNameResolutionContext,
        _target: HirExpression,
        _reads: set[str],
    ) -> None: ...

    def _const_bool(
        self: FlowNameResolutionContext,
        _expr: HirExpression,
    ) -> bool | None: ...

    def _if_variant_union_has_implicit_fallthrough(
        self: FlowNameResolutionContext,
        _stmt: HirIf,
    ) -> bool: ...

    def _implicit_local_writes_in_branch(
        self: FlowNameResolutionContext,
        _body: list[HirStatement],
    ) -> set[str]: ...

    def _is_outer_binding_name(
        self: FlowNameResolutionContext,
        _name: str,
    ) -> bool: ...

    def _is_static_class_interface_simple(
        self: FlowNameResolutionContext,
        _cls: HirClass,
        _seen: set[str],
    ) -> bool: ...

    def _is_static_protocol_simple(
        self: FlowNameResolutionContext,
        _protocol: HirProtocol,
        _seen: set[str],
    ) -> bool: ...

    def _is_static_subclass(
        self: FlowNameResolutionContext,
        _cls_name: str,
        _base_name: str,
    ) -> bool: ...

    def _literal_type(
        self: FlowNameResolutionContext,
        _expr: HirLiteral,
    ) -> HirPrimitiveType: ...

    def _merge_outer_read_marker(
        self: FlowNameResolutionContext,
        _reads: set[str],
    ) -> None: ...

    def _name_error(
        self: FlowNameResolutionContext,
        _message: str,
    ) -> Exception: ...

    def _name_resolution_block_can_fallthrough(
        self: FlowNameResolutionContext,
        _body: list[HirStatement],
    ) -> bool: ...

    def _name_resolution_match_can_fallthrough(
        self: FlowNameResolutionContext,
        _stmt: HirMatch,
    ) -> bool: ...

    def _name_resolution_stmt_stops_current_flow(
        self: FlowNameResolutionContext,
        _stmt: HirStatement,
    ) -> bool: ...

    def _name_resolution_try_can_fallthrough(
        self: FlowNameResolutionContext,
        _stmt: HirTry,
    ) -> bool: ...

    def _outer_read_marker(self: FlowNameResolutionContext) -> set[str]: ...

    def _outer_reads_in_branch(
        self: FlowNameResolutionContext,
        _body: list[HirStatement],
    ) -> set[str]: ...

    def _primitive_type_for_name(
        self: FlowNameResolutionContext,
        _name: str,
    ) -> HirPrimitiveType | None: ...

    def _reachable_if_branch_bodies(
        self: FlowNameResolutionContext,
        _stmt: HirIf,
    ) -> list[list[HirStatement]]: ...

    def _record_outer_read_before_local_write(
        self: FlowNameResolutionContext,
        _name: str,
    ) -> None: ...

    def _set_outer_read_marker(
        self: FlowNameResolutionContext,
        _reads: set[str],
    ) -> None: ...

    def _static_class_has_interface_surface(
        self: FlowNameResolutionContext,
        _cls: HirClass,
        _seen: set[str],
    ) -> bool: ...

    def _static_class_has_method(
        self: FlowNameResolutionContext,
        _cls: HirClass,
        _method_name: str,
        _seen: set[str],
    ) -> bool: ...

    def _static_class_interface_methods(
        self: FlowNameResolutionContext,
        _cls: HirClass,
        _seen: set[str],
    ) -> list[HirFunction]: ...

    def _static_class_satisfies_class_interface(
        self: FlowNameResolutionContext,
        _cls_name: str,
        _interface_name: str,
    ) -> bool | None: ...

    def _static_class_satisfies_protocol(
        self: FlowNameResolutionContext,
        _cls_name: str,
        _protocol_name: str,
    ) -> bool | None: ...

    def _static_condition_bool(
        self: FlowNameResolutionContext,
        _expr: HirExpression,
    ) -> bool | None: ...

    def _static_expr_type(
        self: FlowNameResolutionContext,
        _expr: HirExpression,
    ) -> HirType | None: ...

    def _static_isinstance_bool(
        self: FlowNameResolutionContext,
        _expr: HirExpression,
    ) -> bool | None: ...

    def _static_protocol_methods(
        self: FlowNameResolutionContext,
        _protocol: HirProtocol,
        _seen: set[str],
    ) -> list[HirProtocolMethod]: ...

    def _static_type_annotation(
        self: FlowNameResolutionContext,
        _typ: HirType,
    ) -> HirType | None: ...

    def _static_type_matches_isinstance(
        self: FlowNameResolutionContext,
        _subject_type: HirType,
        _target_type: HirType,
    ) -> bool | None: ...
