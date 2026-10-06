"""Expression-form inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from typing import Protocol, overload, override

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAttr,
    HirClass,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirListLiteral,
    HirRefExpr,
    HirSetLiteral,
    HirSlice,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVrefExpr,
)
from cyc.hir.semantic_analysis.expression_forms import ExpressionFormInferenceMixin

__all__ = ["ExpressionFormAnalyzer", "ExpressionFormHost"]


class ExpressionFormHost(Protocol):
    """声明 expression-form inference 所需的最小语义能力。"""

    @property
    def expression_form_classes(self) -> dict[str, HirClass]:
        """返回 class 索引。"""
        ...

    @expression_form_classes.setter
    def expression_form_classes(self, value: dict[str, HirClass]) -> None:
        """声明 expression-form 所需的 classes 宿主能力。"""

        ...

    @property
    def expression_form_match_narrowing_stack(self) -> list[dict[str, HirType]]:
        """返回 match narrowing 栈。"""
        ...

    @expression_form_match_narrowing_stack.setter
    def expression_form_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """声明 expression-form 所需的 match narrowing stack 宿主能力。"""

        ...

    def expression_form_type_error_cls(self) -> type[Exception]:
        """返回类型错误类。"""
        ...

    def expression_form_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查类型赋值性。"""
        ...

    def expression_form_check_hashable_runtime_type(
        self, typ: HirType, role: str
    ) -> None:
        """检查运行时可哈希性。"""
        ...

    def expression_form_class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """查找 class 对 interface requirement 的实现。"""
        ...

    def expression_form_class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """返回 hard interface requirement。"""
        ...

    def expression_form_class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """返回 interface method surface。"""
        ...

    def expression_form_class_missing_associated_type_bindings(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[str]:
        """返回缺失的 associated type binding。"""
        ...

    def expression_form_class_missing_interface_methods(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[HirFunction]:
        """返回缺失的 interface methods。"""
        ...

    def expression_form_class_satisfies_protocol_runtime(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """判断 class 是否满足运行时 protocol。"""
        ...

    def expression_form_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """转换 cref rvalue。"""
        ...

    def expression_form_coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        """修正 selected ref-like variant member。"""
        ...

    def expression_form_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """转换 storage value。"""
        ...

    def expression_form_ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        """校验 class interface vref。"""
        ...

    def expression_form_ensure_concrete_class(
        self, cls: HirClass, context: str
    ) -> None:
        """校验 class 可实例化。"""
        ...

    def expression_form_ensure_function_inferred(self, func: HirFunction) -> None:
        """确保函数已完成推断。"""
        ...

    def expression_form_ensure_protocol_can_be_runtime_vref(
        self, protocol_type: HirType
    ) -> None:
        """校验 protocol vref。"""
        ...

    def expression_form_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """返回函数有效返回类型。"""
        ...

    def expression_form_infer_class(self, cls: HirClass) -> None:
        """推断 class。"""
        ...

    def expression_form_infer_expr(self, expr: HirExpression) -> None:
        """推断子表达式。"""
        ...

    def expression_form_infer_slice(self, expr: HirSlice) -> None:
        """推断 slice。"""
        ...

    def expression_form_is_class_interface_type(self, typ: HirType | None) -> bool:
        """判断 class interface 类型。"""
        ...

    def expression_form_is_except_binding_state_view_attr(self, expr: HirAttr) -> bool:
        """判断 exception binding state view 属性。"""
        ...

    def expression_form_is_lvalue_expr(self, expr: HirExpression) -> bool:
        """判断 lvalue。"""
        ...

    def expression_form_is_protocol_type(self, typ: HirType) -> bool:
        """判断 protocol 类型。"""
        ...

    def expression_form_is_slice_subscript(self, expr: HirSubscript) -> bool:
        """判断 slice subscript。"""
        ...

    def expression_form_is_slice_type(self, typ: HirType | None) -> bool:
        """判断 slice 类型。"""
        ...

    def expression_form_match_narrowed_expr_type(
        self, expr: HirExpression
    ) -> HirType | None:
        """返回 match narrowing 类型。"""
        ...

    def expression_form_normalize_class_interface_target_type(
        self, typ: HirType
    ) -> HirType:
        """规范化 class interface target。"""
        ...

    def expression_form_normalize_lvalue_candidate(
        self, expr: HirExpression
    ) -> HirExpression:
        """规范化 lvalue candidate。"""
        ...

    def expression_form_resolve_array_size(self, size: object) -> int | str | None:
        """解析数组尺寸。"""
        ...

    def expression_form_resolve_sequence_getitem(
        self, obj_type: HirType, expr: HirSubscript
    ) -> HirFunction | None:
        """解析 sequence getitem。"""
        ...

    @overload
    def expression_form_resolve_type(self, typ: HirType) -> HirType:
        """声明 expression-form 所需的 resolve type 宿主能力。"""

        ...

    @overload
    def expression_form_resolve_type(self, typ: None) -> None:
        """声明 expression-form 所需的 resolve type 宿主能力。"""

        ...

    def expression_form_resolve_type(self, typ: HirType | None) -> HirType | None:
        """声明 expression-form 所需的 resolve type 宿主能力。"""

        ...

    def expression_form_select_variant_member(
        self, variant_type: HirType, value_type: HirType
    ) -> int | None:
        """选择 variant member。"""
        ...

    def expression_form_sequence_item_type(
        self, return_type: HirType | None
    ) -> HirType:
        """解析 sequence item 类型。"""
        ...

    def expression_form_tuple_homogeneous_lvalue_type(
        self, typ: HirTupleType
    ) -> HirType | None:
        """解析 tuple homogeneous lvalue 类型。"""
        ...

    def expression_form_tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        """解析 tuple iterator value 类型。"""
        ...


class ExpressionFormAnalyzer(ExpressionFormInferenceMixin):
    """拥有 ref/cref/vref、属性、下标、literal 与 variant expression 闭包。"""

    _host: ExpressionFormHost
    _type_error_cls: type[Exception]

    def __init__(self, host: ExpressionFormHost) -> None:
        self._host = host
        self._type_error_cls = host.expression_form_type_error_cls()

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._host.expression_form_classes

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._host.expression_form_classes = value

    @property
    @override
    def _match_narrowing_stack(self) -> list[dict[str, HirType]]:
        return self._host.expression_form_match_narrowing_stack

    @_match_narrowing_stack.setter
    def _match_narrowing_stack(self, value: list[dict[str, HirType]]) -> None:
        self._host.expression_form_match_narrowing_stack = value

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.expression_form_check_assignable(declared, inferred)

    @override
    def _check_hashable_runtime_type(self, t: HirType, role: str) -> None:
        self._host.expression_form_check_hashable_runtime_type(t, role)

    @override
    def _class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        return self._host.expression_form_class_concrete_method_for_requirement(
            cls, requirement
        )

    @override
    def _class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        return self._host.expression_form_class_hard_requirement_methods_for_type(
            interface_type
        )

    @override
    def _class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        return self._host.expression_form_class_interface_methods_for_type(
            interface_type
        )

    @override
    def _class_missing_associated_type_bindings_for_interface(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[str]:
        return self._host.expression_form_class_missing_associated_type_bindings(
            interface_type, actual_cls
        )

    @override
    def _class_missing_interface_methods_for_type(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[HirFunction]:
        return self._host.expression_form_class_missing_interface_methods(
            interface_type, actual_cls
        )

    @override
    def _class_satisfies_protocol_runtime(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        return self._host.expression_form_class_satisfies_protocol_runtime(
            cls_type, protocol_type
        )

    @override
    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        return self._host.expression_form_coerce_cref_rvalue(expr, expected_type)

    @override
    def _coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        self._host.expression_form_coerce_selected_ref_like_variant_member(expr)

    @override
    def _coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.expression_form_coerce_storage_value(expr, expected_type)

    @override
    def _ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        self._host.expression_form_ensure_class_interface_can_be_runtime_vref(
            interface_type
        )

    @override
    def _ensure_concrete_class(self, cls: HirClass, context: str) -> None:
        self._host.expression_form_ensure_concrete_class(cls, context)

    @override
    def _ensure_function_inferred(self, func: HirFunction) -> None:
        self._host.expression_form_ensure_function_inferred(func)

    @override
    def _ensure_protocol_can_be_runtime_vref(self, protocol_type: HirType) -> None:
        self._host.expression_form_ensure_protocol_can_be_runtime_vref(protocol_type)

    @override
    def _function_effective_return_type(self, func: HirFunction) -> HirType | None:
        return self._host.expression_form_function_effective_return_type(func)

    @override
    def _infer_class(self, cls: HirClass) -> None:
        self._host.expression_form_infer_class(cls)

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.expression_form_infer_expr(expr)

    @override
    def _infer_slice(self, expr: HirSlice) -> None:
        self._host.expression_form_infer_slice(expr)

    @override
    def _is_class_interface_type(self, typ: HirType | None) -> bool:
        return self._host.expression_form_is_class_interface_type(typ)

    @override
    def _is_except_binding_state_view_attr(self, expr: HirAttr) -> bool:
        return self._host.expression_form_is_except_binding_state_view_attr(expr)

    @override
    def _is_lvalue_expr(self, expr: HirExpression) -> bool:
        return self._host.expression_form_is_lvalue_expr(expr)

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        return self._host.expression_form_is_protocol_type(typ)

    @override
    def _is_slice_subscript(self, expr: HirSubscript) -> bool:
        return self._host.expression_form_is_slice_subscript(expr)

    @override
    def _is_slice_type(self, typ: HirType | None) -> bool:
        return self._host.expression_form_is_slice_type(typ)

    @override
    def _match_narrowed_expr_type(self, expr: HirExpression) -> HirType | None:
        return self._host.expression_form_match_narrowed_expr_type(expr)

    @override
    def _normalize_class_interface_target_type(self, typ: HirType) -> HirType:
        return self._host.expression_form_normalize_class_interface_target_type(typ)

    @override
    def _normalize_lvalue_candidate(self, expr: HirExpression) -> HirExpression:
        return self._host.expression_form_normalize_lvalue_candidate(expr)

    @override
    def _resolve_array_size(self, size: object) -> int | str | None:
        return self._host.expression_form_resolve_array_size(size)

    @override
    def _resolve_sequence_getitem(
        self, obj_type: HirType, expr: HirSubscript
    ) -> HirFunction | None:
        return self._host.expression_form_resolve_sequence_getitem(obj_type, expr)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.expression_form_resolve_type(typ)

    @override
    def _select_variant_member(
        self, variant_type: HirType, value_type: HirType
    ) -> int | None:
        return self._host.expression_form_select_variant_member(
            variant_type, value_type
        )

    @override
    def _sequence_item_type(self, return_type: HirType | None) -> HirType:
        return self._host.expression_form_sequence_item_type(return_type)

    @override
    def _tuple_homogeneous_lvalue_type(self, typ: HirTupleType) -> HirType | None:
        return self._host.expression_form_tuple_homogeneous_lvalue_type(typ)

    @override
    def _tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        return self._host.expression_form_tuple_iter_value_type(typ)

    def infer_ref_expr(self, expr: HirRefExpr) -> None:
        """推断 ref expression。"""

        self._infer_ref_expr(expr)

    def infer_cref_expr(self, expr: HirCrefExpr) -> None:
        """推断 cref expression。"""

        self._infer_cref_expr(expr)

    def infer_cref_load_expr(self, expr: HirCrefLoadExpr) -> None:
        """推断 cref load expression。"""

        self._infer_cref_load_expr(expr)

    def infer_vref_expr(self, expr: HirVrefExpr) -> None:
        """推断 vref expression。"""

        self._infer_vref_expr(expr)

    def infer_unsafe_cast_expr(self, expr: HirUnsafeCastExpr) -> None:
        """推断 unsafe cast expression。"""

        self._infer_unsafe_cast_expr(expr)

    def infer_attr_expr(self, expr: HirAttr) -> None:
        """推断属性 expression。"""

        self._infer_attr_expr(expr)

    def infer_subscript_expr(self, expr: HirSubscript) -> None:
        """推断下标 expression。"""

        self._infer_subscript_expr(expr)

    def infer_array_cons_expr(self, expr: HirArrayConsExpr) -> None:
        """推断 array constructor expression。"""

        self._infer_array_cons_expr(expr)

    def infer_variant_cons_expr(self, expr: HirVariantConsExpr) -> None:
        """推断 variant constructor expression。"""

        self._infer_variant_cons_expr(expr)

    def infer_list_literal(self, expr: HirListLiteral) -> None:
        """推断 list literal。"""

        self._infer_list_literal(expr)

    def infer_tuple_literal(self, expr: HirTupleLiteral) -> None:
        """推断 tuple literal。"""

        self._infer_tuple_literal(expr)

    def infer_dict_literal(self, expr: HirDictLiteral) -> None:
        """推断 dict literal。"""

        self._infer_dict_literal(expr)

    def infer_set_literal(self, expr: HirSetLiteral) -> None:
        """推断 set literal。"""

        self._infer_set_literal(expr)

    def match_narrowed_expr_type(self, expr: HirExpression) -> HirType | None:
        """查询 match narrowing 类型。"""

        return self._match_narrowed_expr_type(expr)

    def class_field_types_for_attr_object(
        self, obj_type: HirUnresolvedType
    ) -> dict[str, HirType]:
        """返回属性接收者的 class 字段类型。"""

        return self._class_field_types_for_attr_object(obj_type)
