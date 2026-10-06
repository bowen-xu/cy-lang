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
    """声明 match-flow inference 所需的最小外部语义能力。"""

    def match_inference_assigned(self) -> set[str]:
        """返回 match inference 的确定赋值集合。"""
        ...

    def match_inference_replace_assigned(self, value: set[str]) -> None:
        """替换 match inference 的确定赋值集合。"""
        ...

    def match_inference_destructor_local_receivers(self) -> set[str]:
        """返回局部析构 receiver 集合。"""
        ...

    def match_inference_replace_destructor_local_receivers(
        self, value: set[str]
    ) -> None:
        """替换局部析构 receiver 集合。"""
        ...

    def match_inference_destructor_self_receivers(self) -> set[str]:
        """返回 self-ref 析构 receiver 集合。"""
        ...

    def match_inference_replace_destructor_self_receivers(
        self, value: set[str]
    ) -> None:
        """替换 self-ref 析构 receiver 集合。"""
        ...

    def match_inference_narrowing_stack(self) -> list[dict[str, HirType]]:
        """返回 match narrowing stack。"""
        ...

    def match_inference_replace_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """替换 match narrowing stack。"""
        ...

    def match_inference_classes(self) -> dict[str, HirClass]:
        """返回 match pattern 使用的 class 索引。"""
        ...

    def match_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """替换 match pattern 使用的 class 索引。"""
        ...

    def match_inference_type_error_cls(self) -> type[Exception]:
        """返回 match inference 类型错误类。"""
        ...

    def match_inference_binop_type(self, expr: HirBinOp) -> HirType:
        """推断 match guard 的二元表达式。"""
        ...

    def match_inference_block_can_fallthrough(
        self, body: list[HirStatement]
    ) -> bool:
        """判断 match 分支是否可 fallthrough。"""
        ...

    def match_inference_destructor_bound_names(
        self, case: HirMatchCase
    ) -> set[str]:
        """返回 match case 的析构绑定名称。"""
        ...

    def match_inference_flow_intersection(
        self, snapshots: Sequence[FlowState]
    ) -> FlowState:
        """合并 match 分支 flow snapshot。"""
        ...

    def match_inference_flow_restore(self, snapshot: FlowState) -> None:
        """恢复 match 分支 flow snapshot。"""
        ...

    def match_inference_flow_snapshot(self) -> FlowState:
        """保存 match 分支 flow snapshot。"""
        ...

    def match_inference_infer_expr(self, expr: HirExpression) -> None:
        """推断 match 表达式。"""
        ...

    def match_inference_infer_flow_body(
        self, body: list[HirStatement]
    ) -> FlowState:
        """推断 match 分支 body 的 flow 状态。"""
        ...

    def match_inference_infer_predeclared_variant_unions(
        self, stmt: HirMatch
    ) -> None:
        """预声明 match 中的 variant union。"""
        ...

    def match_inference_is_subclass(self, cls_name: str, base_name: str) -> bool:
        """判断 class 是否为 nominal subclass。"""
        ...

    def match_inference_isinstance_narrowed_type(
        self,
        subject_type: HirType | None,
        target_type: HirType,
        *,
        truthy: bool = True,
    ) -> HirType | None:
        """执行 isinstance narrowing。"""
        ...

    def match_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查 match binding 的可赋值性。"""
        ...

    def match_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """解析 match pattern 类型。"""
        ...


class MatchFlowInferenceAnalyzer(MatchFlowInferenceMixin):
    """拥有 match pattern、narrowing 与 branch flow 推断的职责闭包。"""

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
        """推断一个 match 语句。"""

        self._infer_match_stmt(stmt)

    def class_field_types(self, class_name: str) -> dict[str, HirType]:
        """返回 match class pattern 使用的字段类型。"""

        return self._class_field_types(class_name)

    def match_case_is_statically_unreachable(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> bool:
        """判断 match case 是否静态不可达。"""

        return self._match_case_is_statically_unreachable(stmt, case)

    def match_can_fallthrough(self, stmt: HirMatch) -> bool:
        """判断 match 是否可能 fallthrough。"""

        return self._match_can_fallthrough(stmt)

    def push_match_case_narrowing(self, stmt: HirMatch, case: HirMatchCase) -> None:
        """压入 match case narrowing。"""

        self._push_match_case_narrowing(stmt, case)

    def match_case_narrowed_type(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> HirType | None:
        """返回 match case narrowing 类型。"""

        return self._match_case_narrowed_type(stmt, case)

    def mark_match_pattern_bindings_assigned(self, case: HirMatchCase) -> None:
        """登记 match pattern bindings。"""

        self._mark_match_pattern_bindings_assigned(case)

    def destructor_bound_names_in_match_case(self, case: HirMatchCase) -> set[str]:
        """返回 match case 中由析构分析关注的绑定名称。"""

        return self._destructor_bound_names_in_match_case(case)
