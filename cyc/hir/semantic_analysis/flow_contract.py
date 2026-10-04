"""HIR 控制流推断的状态模型与宿主能力契约。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import overload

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


def _unimplemented_check_assignable(
    _declared: HirType,
    _inferred: HirType,
) -> None:
    """为仅供静态宿主继承的 contract 提供不可执行默认值。"""

    raise NotImplementedError


@dataclass(slots=True)
class FlowState:
    """保存一个控制流位置的确定赋值、删除与析构接收者状态。"""

    assigned: set[str]
    deleted_refs: set[str]
    local_constructor_receivers: set[str]
    self_ref_receivers: set[str]

    @classmethod
    def empty(cls: type[FlowState]) -> FlowState:
        """创建不包含任何已知事实的控制流状态。"""
        return cls(set(), set(), set(), set())

    def clone(self: FlowState) -> FlowState:
        """返回与当前快照互不共享可变集合的副本。"""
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
        """计算所有可达分支共同成立的控制流事实。"""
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


class FlowInferenceContext:
    """声明 flow fragments 从语义推断宿主消费的强类型能力。"""

    @property
    def _assigned(self) -> set[str]: ...
    @_assigned.setter
    def _assigned(self, _value: set[str]) -> None: ...
    @property
    def _classes(self) -> dict[str, HirClass]: ...
    @_classes.setter
    def _classes(self, _value: dict[str, HirClass]) -> None: ...
    @property
    def _deleted_refs(self) -> set[str]: ...
    @_deleted_refs.setter
    def _deleted_refs(self, _value: set[str]) -> None: ...
    @property
    def _destructor_local_constructor_receivers(self) -> set[str]: ...
    @_destructor_local_constructor_receivers.setter
    def _destructor_local_constructor_receivers(self, _value: set[str]) -> None: ...
    @property
    def _destructor_self_ref_receivers(self) -> set[str]: ...
    @_destructor_self_ref_receivers.setter
    def _destructor_self_ref_receivers(self, _value: set[str]) -> None: ...
    @property
    def _except_depth(self) -> int: ...
    @_except_depth.setter
    def _except_depth(self, _value: int) -> None: ...
    @property
    def _match_narrowing_stack(self) -> list[dict[str, HirType]]: ...
    @_match_narrowing_stack.setter
    def _match_narrowing_stack(
        self, _value: list[dict[str, HirType]]
    ) -> None: ...
    _type_error_cls: type[Exception] = Exception

    def _block_can_fallthrough(
        self: FlowInferenceContext,
        _body: list[HirStatement],
    ) -> bool: ...

    def _binop_type(
        self: FlowInferenceContext,
        _expr: HirBinOp,
    ) -> HirType: ...

    _check_assignable: Callable[[HirType, HirType], None] = (
        _unimplemented_check_assignable
    )

    def _check_except_exception_type(
        self: FlowInferenceContext,
        _exc_type: str,
    ) -> None: ...

    def _class_interface_target_has_surface(
        self: FlowInferenceContext,
        _interface_type: HirType,
    ) -> bool: ...

    def _class_satisfies_class_interface(
        self: FlowInferenceContext,
        _actual_type: HirType,
        _interface_type: HirType,
    ) -> bool | None: ...

    def _class_satisfies_protocol(
        self: FlowInferenceContext,
        _cls_type: HirUnresolvedType,
        _protocol_type: HirType,
    ) -> bool: ...

    def _collect_break_states_in_block(
        self: FlowInferenceContext,
        _body: list[HirStatement],
    ) -> list[FlowState]: ...

    def _collect_break_states_in_if(
        self: FlowInferenceContext,
        _stmt: HirIf,
        _incoming: FlowState,
    ) -> tuple[list[FlowState], FlowState | None]: ...

    def _collect_break_states_in_match(
        self: FlowInferenceContext,
        _stmt: HirMatch,
        _incoming: FlowState,
    ) -> tuple[list[FlowState], FlowState | None]: ...

    def _collect_break_states_in_try(
        self: FlowInferenceContext,
        _stmt: HirTry,
        _incoming: FlowState,
    ) -> tuple[list[FlowState], FlowState | None]: ...

    def _const_bool(
        self: FlowInferenceContext,
        _expr: HirExpression,
    ) -> bool | None: ...

    def _except_binding_inferred_type(
        self: FlowInferenceContext,
        _exc_type: str,
        _except_decl: HirVarDecl,
    ) -> HirType: ...

    def _flow_intersection(
        self: FlowInferenceContext,
        _snapshots: Sequence[FlowState],
    ) -> FlowState: ...

    def _flow_restore(
        self: FlowInferenceContext,
        _snapshot: FlowState,
    ) -> None: ...

    def _flow_snapshot(self: FlowInferenceContext) -> FlowState: ...

    def _destructor_bound_names_in_match_case(
        self: FlowInferenceContext,
        _case: HirMatchCase,
    ) -> set[str]: ...

    def _if_can_fallthrough(
        self: FlowInferenceContext,
        _stmt: HirIf,
    ) -> bool: ...

    def _if_has_implicit_fallthrough(
        self: FlowInferenceContext,
        _stmt: HirIf,
    ) -> bool: ...

    def _if_isinstance_narrowing(
        self: FlowInferenceContext,
        _cond: HirExpression,
        *,
        _truthy: bool,
    ) -> dict[str, HirType] | None: ...

    def _infer_expr(
        self: FlowInferenceContext,
        _expr: HirExpression,
    ) -> None: ...

    def _infer_flow_body(
        self: FlowInferenceContext,
        _body: list[HirStatement],
    ) -> FlowState: ...

    def _infer_for_stmt_flow(
        self: FlowInferenceContext,
        _stmt: HirFor,
    ) -> None: ...

    def _infer_for_stmt(
        self: FlowInferenceContext,
        _stmt: HirFor,
    ) -> None: ...

    def _infer_if_stmt(
        self: FlowInferenceContext,
        _stmt: HirIf,
    ) -> None: ...

    def _infer_predeclared_variant_unions(
        self: FlowInferenceContext,
        _stmt: HirStatement,
    ) -> None: ...

    def _infer_stmt(
        self: FlowInferenceContext,
        _stmt: HirStatement,
    ) -> None: ...

    def _infer_try_stmt(
        self: FlowInferenceContext,
        _stmt: HirTry,
    ) -> None: ...

    def _infer_while_stmt(
        self: FlowInferenceContext,
        _stmt: HirWhile,
    ) -> None: ...

    def _is_class_interface_type(
        self: FlowInferenceContext,
        _typ: HirType | None,
    ) -> bool: ...

    def _is_dynamic_isinstance_subject_type(
        self: FlowInferenceContext,
        _typ: HirType,
    ) -> bool: ...

    def _is_exception_class_name(
        self: FlowInferenceContext,
        _cls_name: str,
    ) -> bool: ...

    def _is_none_type(self: FlowInferenceContext, _typ: HirType) -> bool: ...

    def _is_protocol_type(self: FlowInferenceContext, _typ: HirType) -> bool: ...

    def _is_subclass(
        self: FlowInferenceContext,
        _cls_name: str,
        _base_name: str,
    ) -> bool: ...

    def _isinstance_narrowed_type(
        self: FlowInferenceContext,
        _subject_type: HirType | None,
        _target_type: HirType,
        *,
        _truthy: bool = True,
    ) -> HirType | None: ...

    def _mark_match_pattern_bindings_assigned(
        self: FlowInferenceContext,
        _case: HirMatchCase,
    ) -> None: ...

    def _match_can_fallthrough(
        self: FlowInferenceContext,
        _stmt: HirMatch,
    ) -> bool: ...

    def _match_case_is_statically_unreachable(
        self: FlowInferenceContext,
        _stmt: HirMatch,
        _case: HirMatchCase,
    ) -> bool: ...

    def _match_case_narrowed_type(
        self: FlowInferenceContext,
        _stmt: HirMatch,
        _case: HirMatchCase,
    ) -> HirType | None: ...

    def _match_narrowed_expr_type(
        self: FlowInferenceContext,
        _expr: HirExpression,
    ) -> HirType | None: ...

    def _predeclared_variant_union_decls(
        self: FlowInferenceContext,
        _stmt: HirStatement,
    ) -> list[HirVarDecl]: ...

    def _push_if_condition_narrowings(
        self: FlowInferenceContext,
        _conditions: Sequence[HirExpression],
        *,
        _truthy: bool,
    ) -> None: ...

    def _push_if_isinstance_narrowing(
        self: FlowInferenceContext,
        _cond: HirExpression,
        *,
        _truthy: bool,
    ) -> None: ...

    def _push_match_case_narrowing(
        self: FlowInferenceContext,
        _stmt: HirMatch,
        _case: HirMatchCase,
    ) -> None: ...

    def _reachable_if_branch_specs(
        self: FlowInferenceContext,
        _stmt: HirIf,
    ) -> list[list[HirStatement]]: ...

    @overload
    def _resolve_type(self: FlowInferenceContext, _typ: HirType) -> HirType: ...
    @overload
    def _resolve_type(self: FlowInferenceContext, _typ: None) -> None: ...
    def _resolve_type(
        self: FlowInferenceContext, _typ: HirType | None
    ) -> HirType | None:
        raise NotImplementedError

    def _static_isinstance_bool(
        self: FlowInferenceContext,
        _expr: HirExpression,
    ) -> bool | None: ...

    def _static_type_matches_isinstance(
        self: FlowInferenceContext,
        _subject_type: HirType,
        _target_type: HirType,
    ) -> bool | None: ...

    def _stmt_stops_current_flow(
        self: FlowInferenceContext,
        _stmt: HirStatement,
    ) -> bool: ...

    def _try_can_fallthrough(
        self: FlowInferenceContext,
        _stmt: HirTry,
    ) -> bool: ...

    def _while_true_break_states(
        self: FlowInferenceContext,
        _body: list[HirStatement],
        _incoming: FlowState,
    ) -> list[FlowState]: ...

    def _while_can_fallthrough(
        self: FlowInferenceContext,
        _stmt: HirWhile,
    ) -> bool: ...
