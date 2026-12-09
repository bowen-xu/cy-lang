"""For-loop inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, overload, override

from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirExpression,
    HirFor,
    HirFunction,
    HirListType,
    HirSetType,
    HirStatement,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.semantic_analysis.loops import LoopInferenceMixin

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.type_inference_session import TypeInferenceState

__all__ = ["LoopInferenceAnalyzer", "LoopInferenceHost"]


class LoopInferenceHost(Protocol):
    """声明 loop inference 所需的最小外部语义能力。"""

    def loop_inference_state(self) -> TypeInferenceState:
        """返回当前函数级 loop 状态。"""
        ...

    def loop_inference_type_error_cls(self) -> type[Exception]:
        """返回 loop inference 类型错误类。"""
        ...

    def loop_inference_assigned(self) -> set[str]:
        """返回当前确定赋值集合。"""
        ...

    def loop_inference_replace_assigned(self, value: set[str]) -> None:
        """替换当前确定赋值集合。"""
        ...

    def loop_inference_deleted_refs(self) -> set[str]:
        """返回当前已删除引用集合。"""
        ...

    def loop_inference_replace_deleted_refs(self, value: set[str]) -> None:
        """替换当前已删除引用集合。"""
        ...

    def loop_inference_destructor_local_receivers(self) -> set[str]:
        """返回局部构造器析构 receiver 集合。"""
        ...

    def loop_inference_replace_destructor_local_receivers(
        self, value: set[str]
    ) -> None:
        """替换局部构造器析构 receiver 集合。"""
        ...

    def loop_inference_destructor_self_receivers(self) -> set[str]:
        """返回 self-ref 析构 receiver 集合。"""
        ...

    def loop_inference_replace_destructor_self_receivers(
        self, value: set[str]
    ) -> None:
        """替换 self-ref 析构 receiver 集合。"""
        ...

    def loop_inference_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """转换 loop iterable 的 cref rvalue。"""
        ...

    def loop_inference_infer_expr(self, expr: HirExpression) -> None:
        """推断 loop iterable 表达式。"""
        ...

    def loop_inference_infer_stmt(self, stmt: HirStatement) -> None:
        """推断 loop body 语句。"""
        ...

    def loop_inference_mark_ref_reassigned(self, name: str) -> None:
        """标记 loop target 的 ref 已重新赋值。"""
        ...

    def loop_inference_sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """返回 sequence protocol 方法。"""
        ...

    def loop_inference_iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """返回 iterator protocol 方法。"""
        ...

    def loop_inference_sequence_item_type(self, return_type: HirType | None) -> HirType:
        """返回 sequence item 类型。"""
        ...

    def loop_inference_tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        """返回 tuple iterator value 类型。"""
        ...

    def loop_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """解析 loop iterable 类型。"""
        ...

    def loop_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """校验 loop target 重定义既有变量时的类型可赋值性。"""
        ...


class LoopInferenceAnalyzer(LoopInferenceMixin):
    """拥有 for target、iterable family 与 lowering metadata 推断的职责闭包。"""

    _host: LoopInferenceHost
    _type_error_cls: type[Exception]

    def __init__(self, host: LoopInferenceHost) -> None:
        self._host = host
        self._type_error_cls = host.loop_inference_type_error_cls()

    @property
    @override
    def _state(self) -> TypeInferenceState:
        return self._host.loop_inference_state()

    @property
    @override
    def _assigned(self) -> set[str]:
        return self._host.loop_inference_assigned()

    @_assigned.setter
    def _assigned(self, value: set[str]) -> None:
        self._host.loop_inference_replace_assigned(value)

    @property
    @override
    def _deleted_refs(self) -> set[str]:
        return self._host.loop_inference_deleted_refs()

    @_deleted_refs.setter
    def _deleted_refs(self, value: set[str]) -> None:
        self._host.loop_inference_replace_deleted_refs(value)

    @property
    @override
    def _destructor_local_constructor_receivers(self) -> set[str]:
        return self._host.loop_inference_destructor_local_receivers()

    @_destructor_local_constructor_receivers.setter
    def _destructor_local_constructor_receivers(self, value: set[str]) -> None:
        self._host.loop_inference_replace_destructor_local_receivers(value)

    @property
    @override
    def _destructor_self_ref_receivers(self) -> set[str]:
        return self._host.loop_inference_destructor_self_receivers()

    @_destructor_self_ref_receivers.setter
    def _destructor_self_ref_receivers(self, value: set[str]) -> None:
        self._host.loop_inference_replace_destructor_self_receivers(value)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.loop_inference_resolve_type(typ)

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.loop_inference_check_assignable(declared, inferred)

    @override
    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        return self._host.loop_inference_coerce_cref_rvalue(expr, expected_type)

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.loop_inference_infer_expr(expr)

    @override
    def _infer_stmt(self, stmt: HirStatement) -> None:
        self._host.loop_inference_infer_stmt(stmt)

    @override
    def _mark_ref_reassigned(self, name: str) -> None:
        self._host.loop_inference_mark_ref_reassigned(name)

    @override
    def _sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        return self._host.loop_inference_sequence_protocol_methods(typ)

    @override
    def _iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        return self._host.loop_inference_iterator_protocol_methods(typ)

    @override
    def _sequence_item_type(self, return_type: HirType | None) -> HirType:
        return self._host.loop_inference_sequence_item_type(return_type)

    @override
    def _tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        return self._host.loop_inference_tuple_iter_value_type(typ)

    def infer_for_stmt(self, stmt: HirFor) -> None:
        """推断一个 for 语句。"""

        self._infer_for_stmt(stmt)

    def array_iterator_type(self, typ: HirArrayType) -> HirUnresolvedType:
        """返回 array iterator 类型。"""

        return self._array_iterator_type(typ)

    def dict_iterator_type(self, typ: HirDictType) -> HirUnresolvedType:
        """返回 dict iterator 类型。"""

        return self._dict_iterator_type(typ)

    def dict_view_iterator_type(self, typ: HirUnresolvedType) -> HirUnresolvedType:
        """返回 dict-view iterator 类型。"""

        return self._dict_view_iterator_type(typ)

    def dict_view_type(self, typ: HirDictType, view_name: str) -> HirUnresolvedType:
        """返回 dict view 类型。"""

        return self._dict_view_type(typ, view_name)

    def list_iterator_type(self, typ: HirListType) -> HirUnresolvedType:
        """返回 list iterator 类型。"""

        return self._list_iterator_type(typ)

    def set_iterator_type(self, typ: HirSetType) -> HirUnresolvedType:
        """返回 set iterator 类型。"""

        return self._set_iterator_type(typ)

    def tuple_iterator_type(self, typ: HirTupleType) -> HirUnresolvedType:
        """返回 tuple iterator 类型。"""

        return self._tuple_iterator_type(typ)

    def is_dict_view_type(self, typ: HirType | None) -> bool:
        """判断类型是否为 dict view。"""

        return typ is not None and self._is_dict_view_type(typ)

    def is_supported_for_iterable_type(self, typ: HirType) -> bool:
        """判断类型是否支持 for iterable。"""

        return self._is_supported_for_iterable_type(typ)
