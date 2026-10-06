"""Variable inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from typing import Protocol, overload, override

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirType,
    HirTypeAlias,
    HirVarDecl,
    HirVariantConsExpr,
)
from cyc.hir.semantic_analysis.variables import VariableInferenceMixin

__all__ = ["VariableInferenceAnalyzer", "VariableInferenceHost"]


class VariableInferenceHost(Protocol):
    """声明 variable inference 所需的最小外部语义能力。"""

    def variable_inference_assigned(self) -> set[str]:
        """返回确定赋值集合。"""
        ...

    def variable_inference_replace_assigned(self, value: set[str]) -> None:
        """替换确定赋值集合。"""
        ...

    def variable_inference_deleted_refs(self) -> set[str]:
        """返回已删除引用集合。"""
        ...

    def variable_inference_replace_deleted_refs(self, value: set[str]) -> None:
        """替换已删除引用集合。"""
        ...

    def variable_inference_destructor_local_receivers(self) -> set[str]:
        """返回局部析构 receiver 集合。"""
        ...

    def variable_inference_replace_destructor_local_receivers(
        self, value: set[str]
    ) -> None:
        """替换局部析构 receiver 集合。"""
        ...

    def variable_inference_destructor_self_receivers(self) -> set[str]:
        """返回 self-ref 析构 receiver 集合。"""
        ...

    def variable_inference_replace_destructor_self_receivers(
        self, value: set[str]
    ) -> None:
        """替换 self-ref 析构 receiver 集合。"""
        ...

    def variable_inference_match_narrowing_stack(
        self,
    ) -> list[dict[str, HirType]]:
        """返回 match narrowing stack。"""
        ...

    def variable_inference_replace_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """替换 match narrowing stack。"""
        ...

    def variable_inference_classes(self) -> dict[str, HirClass]:
        """返回 class 索引。"""
        ...

    def variable_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """替换 class 索引。"""
        ...

    def variable_inference_class_aliases(self) -> dict[str, HirClass]:
        """返回 class alias 索引。"""
        ...

    def variable_inference_replace_class_aliases(
        self, value: dict[str, HirClass]
    ) -> None:
        """替换 class alias 索引。"""
        ...

    def variable_inference_type_aliases(self) -> dict[str, HirType]:
        """返回 type alias 索引。"""
        ...

    def variable_inference_replace_type_aliases(
        self, value: dict[str, HirType]
    ) -> None:
        """替换 type alias 索引。"""
        ...

    def variable_inference_type_error_cls(self) -> type[Exception]:
        """返回 variable inference 类型错误类。"""
        ...

    def variable_inference_attach_type_alias_metadata(self, alias: HirTypeAlias) -> None:
        """附加 type alias constructor metadata。"""
        ...

    def variable_inference_bind_cref_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        """绑定 cref 参数。"""
        ...

    def variable_inference_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """将值装箱为 variant。"""
        ...

    def variable_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查赋值性。"""
        ...

    def variable_inference_check_numeric_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查显式数值转换赋值性。"""
        ...

    def variable_inference_check_function_value_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        """检查 callable value 的 runtime escape。"""
        ...

    def variable_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """转换 protocol storage 值。"""
        ...

    def variable_inference_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """转换 storage 值。"""
        ...

    def variable_inference_current_function_is_destructor(self) -> bool:
        """判断当前函数是否为 destructor。"""
        ...

    def variable_inference_destructor_class_has_cleanup_risk(
        self, cls: HirClass, visiting: set[int]
    ) -> bool:
        """判断 destructor class 是否有 cleanup 风险。"""
        ...

    def variable_inference_destructor_constructor_call_is_static_no_unwind(
        self,
        target: HirClass,
        ctor: HirFunction | None,
        *,
        require_current_destructor: bool = True,
    ) -> bool:
        """判断 constructor call 是否 static 且不 unwind。"""
        ...

    def variable_inference_destructor_constructor_expr_class(
        self, expr: HirCall
    ) -> HirClass | None:
        """返回 constructor expression 的 class。"""
        ...

    def variable_inference_destructor_expr_is_safe_local_constructor_field_receiver(
        self, expr: HirExpression | None, local_receivers: set[str]
    ) -> bool:
        """判断 destructor receiver 是否为安全局部构造字段。"""
        ...

    def variable_inference_ensure_function_inferred(self, func: HirFunction) -> None:
        """确保函数已完成推断。"""
        ...

    def variable_inference_infer_expr(self, expr: HirExpression) -> None:
        """推断变量初始化表达式。"""
        ...

    def variable_inference_infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """按 storage 类型推断表达式。"""
        ...

    def variable_inference_is_protocol_type(self, typ: HirType) -> bool:
        """判断类型是否为 protocol。"""
        ...

    def variable_inference_is_variant_target(self, typ: HirType) -> bool:
        """判断类型是否为 variant target。"""
        ...

    def variable_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """返回 protocol storage 类型。"""
        ...

    def variable_inference_resolve_class_assign_initializer(
        self, decl: HirVarDecl
    ) -> None:
        """解析 class assignment initializer。"""
        ...

    def variable_inference_specialize_function_value(
        self, target: HirFunction, declared: HirType
    ) -> HirFunction:
        """按 callable 类型特化函数值。"""
        ...

    def variable_inference_storage_type_context(self, typ: HirType) -> HirType:
        """返回 storage context 类型。"""
        ...

    def variable_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """解析变量类型。"""
        ...


class VariableInferenceAnalyzer(VariableInferenceMixin):
    """拥有变量声明、初始化、赋值与 destructor receiver 分析的职责闭包。"""

    _host: VariableInferenceHost
    _type_error_cls: type[Exception]

    def __init__(self, host: VariableInferenceHost) -> None:
        self._host = host
        self._type_error_cls = host.variable_inference_type_error_cls()

    @property
    @override
    def _assigned(self) -> set[str]:
        return self._host.variable_inference_assigned()

    @_assigned.setter
    def _assigned(self, value: set[str]) -> None:
        self._host.variable_inference_replace_assigned(value)

    @property
    @override
    def _deleted_refs(self) -> set[str]:
        return self._host.variable_inference_deleted_refs()

    @_deleted_refs.setter
    def _deleted_refs(self, value: set[str]) -> None:
        self._host.variable_inference_replace_deleted_refs(value)

    @property
    @override
    def _destructor_local_constructor_receivers(self) -> set[str]:
        return self._host.variable_inference_destructor_local_receivers()

    @_destructor_local_constructor_receivers.setter
    def _destructor_local_constructor_receivers(self, value: set[str]) -> None:
        self._host.variable_inference_replace_destructor_local_receivers(value)

    @property
    @override
    def _destructor_self_ref_receivers(self) -> set[str]:
        return self._host.variable_inference_destructor_self_receivers()

    @_destructor_self_ref_receivers.setter
    def _destructor_self_ref_receivers(self, value: set[str]) -> None:
        self._host.variable_inference_replace_destructor_self_receivers(value)

    @property
    @override
    def _match_narrowing_stack(self) -> list[dict[str, HirType]]:
        return self._host.variable_inference_match_narrowing_stack()

    @_match_narrowing_stack.setter
    def _match_narrowing_stack(self, value: list[dict[str, HirType]]) -> None:
        self._host.variable_inference_replace_match_narrowing_stack(value)

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._host.variable_inference_classes()

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._host.variable_inference_replace_classes(value)

    @property
    @override
    def _class_aliases(self) -> dict[str, HirClass]:
        return self._host.variable_inference_class_aliases()

    @_class_aliases.setter
    def _class_aliases(self, value: dict[str, HirClass]) -> None:
        self._host.variable_inference_replace_class_aliases(value)

    @property
    @override
    def _type_aliases(self) -> dict[str, HirType]:
        return self._host.variable_inference_type_aliases()

    @_type_aliases.setter
    def _type_aliases(self, value: dict[str, HirType]) -> None:
        self._host.variable_inference_replace_type_aliases(value)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.variable_inference_resolve_type(typ)

    @override
    def _attach_type_alias_constructor_metadata(self, alias: HirTypeAlias) -> None:
        self._host.variable_inference_attach_type_alias_metadata(alias)

    @override
    def _bind_cref_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        return self._host.variable_inference_bind_cref_argument(expr, expected_type)

    @override
    def _box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        return self._host.variable_inference_box_variant_expr(target_type, value)

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.variable_inference_check_assignable(declared, inferred)

    @override
    def _check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        self._host.variable_inference_check_numeric_assignable(declared, inferred)

    @override
    def _check_function_value_runtime_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        self._host.variable_inference_check_function_value_escape(
            declared, value, context=context
        )

    @override
    def _coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        return self._host.variable_inference_coerce_protocol_value(expected_type, expr)

    @override
    def _coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.variable_inference_coerce_storage_value(expr, expected_type)

    @override
    def _current_function_is_destructor(self) -> bool:
        return self._host.variable_inference_current_function_is_destructor()

    @override
    def _destructor_class_has_cleanup_risk(
        self, cls: HirClass, visiting: set[int]
    ) -> bool:
        return self._host.variable_inference_destructor_class_has_cleanup_risk(
            cls, visiting
        )

    @override
    def _destructor_constructor_call_is_static_no_unwind(
        self,
        target: HirClass,
        ctor: HirFunction | None,
        *,
        require_current_destructor: bool = True,
    ) -> bool:
        return self._host.variable_inference_destructor_constructor_call_is_static_no_unwind(
            target, ctor, require_current_destructor=require_current_destructor
        )

    @override
    def _destructor_constructor_expr_class(self, expr: HirCall) -> HirClass | None:
        return self._host.variable_inference_destructor_constructor_expr_class(expr)

    @override
    def _destructor_expr_is_safe_local_constructor_field_receiver(
        self, expr: HirExpression | None, local_receivers: set[str]
    ) -> bool:
        checker = (
            self._host
            .variable_inference_destructor_expr_is_safe_local_constructor_field_receiver
        )
        return checker(expr, local_receivers)

    @override
    def _ensure_function_inferred(self, func: HirFunction) -> None:
        self._host.variable_inference_ensure_function_inferred(func)

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.variable_inference_infer_expr(expr)

    @override
    def _infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.variable_inference_infer_storage_expr(expr, expected_type)

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        return self._host.variable_inference_is_protocol_type(typ)

    @override
    def _is_variant_target(self, typ: HirType) -> bool:
        return self._host.variable_inference_is_variant_target(typ)

    @override
    def _protocol_storage_type(self, typ: HirType) -> HirType:
        return self._host.variable_inference_protocol_storage_type(typ)

    @override
    def _resolve_class_assign_initializer(self, decl: HirVarDecl) -> None:
        self._host.variable_inference_resolve_class_assign_initializer(decl)

    @override
    def _specialize_function_value_for_callable_type(
        self, target: HirFunction, declared: HirType
    ) -> HirFunction:
        return self._host.variable_inference_specialize_function_value(target, declared)

    @override
    def _storage_type_context(self, typ: HirType) -> HirType:
        return self._host.variable_inference_storage_type_context(typ)

    def infer_var_decl(self, decl: HirVarDecl) -> None:
        """推断变量声明。"""

        self._infer_var_decl(decl)

    def coerce_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """转换 type-object 变量值。"""

        return self._coerce_type_object_value(expr, expected_type)

    def mark_ref_reassigned(self, name: str) -> None:
        """标记 ref 变量已重新赋值。"""

        self._mark_ref_reassigned(name)

    def mark_deleted_ref_name(self, target: HirExpression) -> None:
        """标记变量引用已删除。"""

        self._mark_deleted_ref_name(target)
