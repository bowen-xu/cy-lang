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
    """声明 flow inference 所需的最小外部语义能力。"""

    @property
    def flow_inference_assigned(self) -> set[str]:
        """返回确定赋值集合。"""

        ...

    @flow_inference_assigned.setter
    def flow_inference_assigned(self, value: set[str]) -> None:
        """替换确定赋值集合。"""

        ...

    @property
    def flow_inference_classes(self) -> dict[str, HirClass]:
        """返回 class 索引。"""

        ...

    @flow_inference_classes.setter
    def flow_inference_classes(self, value: dict[str, HirClass]) -> None:
        """替换 class 索引。"""

        ...

    @property
    def flow_inference_deleted_refs(self) -> set[str]:
        """返回已删除 ref 集合。"""

        ...

    @flow_inference_deleted_refs.setter
    def flow_inference_deleted_refs(self, value: set[str]) -> None:
        """替换已删除 ref 集合。"""

        ...

    @property
    def flow_inference_local_constructor_receivers(self) -> set[str]:
        """返回局部构造器析构 receiver 集合。"""

        ...

    @flow_inference_local_constructor_receivers.setter
    def flow_inference_local_constructor_receivers(self, value: set[str]) -> None:
        """替换局部构造器析构 receiver 集合。"""

        ...

    @property
    def flow_inference_self_ref_receivers(self) -> set[str]:
        """返回 self-ref 析构 receiver 集合。"""

        ...

    @flow_inference_self_ref_receivers.setter
    def flow_inference_self_ref_receivers(self, value: set[str]) -> None:
        """替换 self-ref 析构 receiver 集合。"""

        ...

    @property
    def flow_inference_except_depth(self) -> int:
        """返回 except 嵌套深度。"""

        ...

    @flow_inference_except_depth.setter
    def flow_inference_except_depth(self, value: int) -> None:
        """替换 except 嵌套深度。"""

        ...

    @property
    def flow_inference_match_narrowing_stack(self) -> list[dict[str, HirType]]:
        """返回 match narrowing 栈。"""

        ...

    @flow_inference_match_narrowing_stack.setter
    def flow_inference_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """替换 match narrowing 栈。"""

        ...

    def flow_inference_type_error_cls(self) -> type[Exception]:
        """返回类型错误异常类。"""

        ...

    def flow_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查赋值兼容性。"""

        ...

    def flow_inference_binop_type(self, expr: HirBinOp) -> HirType:
        """返回二元表达式类型。"""

        ...

    def flow_inference_destructor_bound_names_in_match_case(
        self, case: HirMatchCase
    ) -> set[str]:
        """返回 match case 的析构绑定名称。"""

        ...

    def flow_inference_class_interface_target_has_surface(
        self, interface_type: HirType
    ) -> bool:
        """判断 class interface 是否有可检查 surface。"""

        ...

    def flow_inference_class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        """判断 class 是否满足 class interface。"""

        ...

    def flow_inference_class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """判断 class 是否满足 protocol。"""

        ...

    def flow_inference_infer_expr(self, expr: HirExpression) -> None:
        """推断表达式。"""

        ...

    def flow_inference_infer_for_stmt(self, stmt: HirFor) -> None:
        """推断 for 语句本体。"""

        ...

    def flow_inference_infer_stmt(self, stmt: HirStatement) -> None:
        """推断一条语句。"""

        ...

    def flow_inference_is_class_interface_type(
        self, typ: HirType | None
    ) -> bool:
        """判断类型是否为 class interface。"""

        ...

    def flow_inference_is_exception_class_name(self, name: str) -> bool:
        """判断名称是否为异常 class。"""

        ...

    def flow_inference_is_none_type(self, typ: HirType) -> bool:
        """判断类型是否为 None。"""

        ...

    def flow_inference_is_protocol_type(self, typ: HirType) -> bool:
        """判断类型是否为 protocol。"""

        ...

    def flow_inference_is_subclass(self, cls_name: str, base_name: str) -> bool:
        """判断 class 是否为指定基类的子类。"""

        ...

    def flow_inference_mark_match_pattern_bindings_assigned(
        self, case: HirMatchCase
    ) -> None:
        """登记 match pattern 绑定。"""

        ...

    def flow_inference_match_can_fallthrough(self, stmt: HirMatch) -> bool:
        """判断 match 是否可能 fallthrough。"""

        ...

    def flow_inference_match_case_is_statically_unreachable(
        self, stmt: HirMatch, *, case: HirMatchCase
    ) -> bool:
        """判断 match case 是否静态不可达。"""

        ...

    def flow_inference_match_case_narrowed_type(
        self, stmt: HirMatch, *, case: HirMatchCase
    ) -> HirType | None:
        """返回 match case 的 narrowed 类型。"""

        ...

    def flow_inference_match_narrowed_expr_type(
        self, expr: HirExpression
    ) -> HirType | None:
        """返回表达式的 match narrowing 类型。"""

        ...

    def flow_inference_push_match_case_narrowing(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> None:
        """压入 match case narrowing。"""

        ...

    def flow_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """解析 flow 使用的类型。"""

        ...


class FlowInferenceAnalyzer(FlowInferenceMixin):
    """拥有 flow state、branch、loop 与 try 分支推断职责闭包。"""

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
        """推断 statement flow。"""

        self._infer_stmt(stmt)

    def infer_for_stmt_flow(self, stmt: HirFor) -> None:
        """推断 for 语句的控制流状态。"""

        self._infer_for_stmt_flow(stmt)

    def infer_if_stmt(self, stmt: HirIf) -> None:
        """推断 if 语句的控制流状态。"""

        self._infer_if_stmt(stmt)

    def infer_try_stmt(self, stmt: HirTry) -> None:
        """推断 try 语句的控制流状态。"""

        self._infer_try_stmt(stmt)

    def infer_while_stmt(self, stmt: HirWhile) -> None:
        """推断 while 语句的控制流状态。"""

        self._infer_while_stmt(stmt)

    def infer_flow_body(self, body: list[HirStatement]) -> FlowState:
        """推断一个 flow body 并返回其状态快照。"""

        return self._infer_flow_body(body)

    def flow_snapshot(self) -> FlowState:
        """保存当前 flow 状态。"""

        return self._flow_snapshot()

    def flow_restore(self, snapshot: FlowState) -> None:
        """恢复 flow 状态。"""

        self._flow_restore(snapshot)

    def flow_intersection(self, snapshots: Sequence[FlowState]) -> FlowState:
        """合并多个 flow 状态。"""

        return self._flow_intersection(snapshots)

    def block_can_fallthrough(self, body: list[HirStatement]) -> bool:
        """判断语句块是否可能继续向后执行。"""

        return self._block_can_fallthrough(body)

    def stmt_stops_current_flow(self, stmt: HirStatement) -> bool:
        """判断语句是否终止当前控制流。"""

        return self._stmt_stops_current_flow(stmt)

    def infer_predeclared_variant_unions(self, stmt: HirStatement) -> None:
        """解析语句预声明的 variant union。"""

        self._infer_predeclared_variant_unions(stmt)

    def isinstance_narrowed_type(
        self,
        subject_type: HirType | None,
        target_type: HirType,
        *,
        truthy: bool = True,
    ) -> HirType | None:
        """计算 isinstance 条件下的 narrowed 类型。"""

        return self._isinstance_narrowed_type(
            subject_type, target_type, truthy=truthy
        )

    def check_except_exception_type(self, exc_type: str) -> None:
        """校验 except 类型是否为异常类型。"""

        self._check_except_exception_type(exc_type)

    def except_binding_inferred_type(
        self, exc_type: str, except_decl: HirVarDecl
    ) -> HirType:
        """推导 except 绑定的类型。"""

        return self._except_binding_inferred_type(exc_type, except_decl)

    def try_can_fallthrough(self, stmt: HirTry) -> bool:
        """判断 try 语句是否可能继续向后执行。"""

        return self._try_can_fallthrough(stmt)
