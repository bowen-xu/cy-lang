"""Call inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol, TypeVar, overload, override

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirGenericParam,
    HirNewExpr,
    HirNode,
    HirParam,
    HirStatement,
    HirType,
    HirVariantConsExpr,
)
from cyc.hir.scope_contract import OverloadSetView
from cyc.hir.semantic_analysis.calls import CallInferenceMixin

__all__ = ["CallInferenceAnalyzer", "CallInferenceHost"]

_TransformNodeT = TypeVar("_TransformNodeT", HirExpression, HirStatement)


class CallInferenceHost(Protocol):
    """声明 call inference 所需的最小外部语义能力。"""

    def call_inference_classes(self) -> dict[str, HirClass]:
        """返回 class 索引。"""
        ...

    def call_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """替换 class 索引。"""
        ...

    def call_inference_current_generic_params(self) -> list[HirGenericParam]:
        """返回当前 generic 参数。"""
        ...

    def call_inference_replace_current_generic_params(
        self, value: list[HirGenericParam]
    ) -> None:
        """替换当前 generic 参数。"""
        ...

    def call_inference_current_class(self) -> HirClass | None:
        """返回当前 class。"""
        ...

    def call_inference_replace_current_class(self, value: HirClass | None) -> None:
        """替换当前 class。"""
        ...

    def call_inference_mono_instances(self) -> list[HirFunction]:
        """返回已生成的函数特化实例。"""
        ...

    def call_inference_replace_mono_instances(
        self, value: list[HirFunction]
    ) -> None:
        """替换函数特化实例列表。"""
        ...

    def call_inference_type_error_cls(self) -> type[Exception]:
        """返回 call inference 类型错误类。"""
        ...

    def call_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查函数特化中的类型赋值性。"""
        ...

    def call_inference_infer_expr(self, expr: HirExpression) -> None:
        """推断函数特化所需的表达式。"""
        ...

    def call_inference_bind_cref_argument(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """绑定 cref 参数。"""
        ...

    def call_inference_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """装箱 variant 参数。"""
        ...

    def call_inference_check_destructor_call_boundary(
        self,
        target: HirFunction | None,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> None:
        """检查 destructor call 边界。"""
        ...

    def call_inference_check_numeric_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查显式数值转换赋值性。"""
        ...

    def call_inference_coerce_closed_interface_argument(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
        source_name: str,
        source_label: str,
    ) -> HirExpression:
        """转换 closed interface 参数。"""
        ...

    def call_inference_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """转换 cref rvalue。"""
        ...

    def call_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """转换 protocol 参数值。"""
        ...

    def call_inference_coerce_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """转换 type-object 参数值。"""
        ...

    def call_inference_current_function_is_destructor(self) -> bool:
        """判断当前函数是否为 destructor。"""
        ...

    def call_inference_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """返回函数的有效返回类型。"""
        ...

    def call_inference_check_function_value_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        """检查 callable value 的 runtime escape。"""
        ...

    def call_inference_class_interface_target_has_surface(
        self, interface_type: HirType
    ) -> bool:
        """判断 class interface 是否具有可用 surface。"""
        ...

    def call_inference_infer_function(self, func: HirFunction) -> None:
        """推断函数。"""
        ...

    def call_inference_infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """按 storage 类型推断表达式。"""
        ...

    def call_inference_interface_callable_label(
        self, func: HirFunction | None
    ) -> str:
        """返回 interface callable 标签。"""
        ...

    def call_inference_is_protocol_type(self, typ: HirType) -> bool:
        """判断类型是否为 protocol。"""
        ...

    def call_inference_is_variant_target(self, typ: HirType) -> bool:
        """判断类型是否为 variant target。"""
        ...

    def call_inference_mark_deleted_ref_name(self, target: HirExpression) -> None:
        """标记已删除引用。"""
        ...

    def call_inference_resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """解析 constructor。"""
        ...

    def call_inference_runtime_kw_unpack_overload_target(
        self,
        expr: HirCall,
        overloads: OverloadSetView[HirFunction] | OverloadSetView[HirNode] | None,
        display_name: str,
    ) -> HirFunction | None:
        """解析 runtime keyword unpack overload target。"""
        ...

    def call_inference_expand_runtime_kw_star_call_args(
        self, expr: HirCall, target: HirFunction, *, skip_self: bool = False
    ) -> None:
        """展开 runtime keyword-star 参数。"""
        ...

    def call_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """解析调用类型。"""
        ...


class CallInferenceAnalyzer(CallInferenceMixin):
    """拥有函数调用解析、参数补全与 coercion 的职责闭包。"""

    _host: CallInferenceHost
    _type_error_cls: type[Exception]

    def __init__(self, host: CallInferenceHost) -> None:
        self._host = host
        self._type_error_cls = host.call_inference_type_error_cls()

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._host.call_inference_classes()

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._host.call_inference_replace_classes(value)

    @property
    @override
    def _current_generic_params(self) -> list[HirGenericParam]:
        return self._host.call_inference_current_generic_params()

    @_current_generic_params.setter
    def _current_generic_params(self, value: list[HirGenericParam]) -> None:
        self._host.call_inference_replace_current_generic_params(value)

    @property
    @override
    def _current_class(self) -> HirClass | None:
        return self._host.call_inference_current_class()

    @_current_class.setter
    def _current_class(self, value: HirClass | None) -> None:
        self._host.call_inference_replace_current_class(value)

    @property
    @override
    def _mono_instances(self) -> list[HirFunction]:
        return self._host.call_inference_mono_instances()

    @_mono_instances.setter
    def _mono_instances(self, value: list[HirFunction]) -> None:
        self._host.call_inference_replace_mono_instances(value)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.call_inference_resolve_type(typ)

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.call_inference_check_assignable(declared, inferred)

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.call_inference_infer_expr(expr)

    @override
    def _bind_cref_argument(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.call_inference_bind_cref_argument(expr, expected_type)

    @override
    def _box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        return self._host.call_inference_box_variant_expr(target_type, value)

    @override
    def _check_destructor_call_boundary(
        self,
        target: HirFunction | None,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> None:
        self._host.call_inference_check_destructor_call_boundary(
            target,
            allow_self_method=allow_self_method,
            allow_self_field_method=allow_self_field_method,
            allow_local_constructor_method=allow_local_constructor_method,
        )

    @override
    def _check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        self._host.call_inference_check_numeric_assignable(declared, inferred)

    @override
    def _coerce_closed_interface_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
        source_name: str,
        source_label: str,
    ) -> HirExpression:
        return self._host.call_inference_coerce_closed_interface_argument(
            arg,
            param,
            generic_params=generic_params,
            source_name=source_name,
            source_label=source_label,
        )

    @override
    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        return self._host.call_inference_coerce_cref_rvalue(expr, expected_type)

    @override
    def _coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        return self._host.call_inference_coerce_protocol_value(expected_type, expr)

    @override
    def _coerce_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.call_inference_coerce_type_object_value(expr, expected_type)

    @override
    def _current_function_is_destructor(self) -> bool:
        return self._host.call_inference_current_function_is_destructor()

    @override
    def _function_effective_return_type(self, func: HirFunction) -> HirType | None:
        return self._host.call_inference_function_effective_return_type(func)

    @override
    def _check_function_value_runtime_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        self._host.call_inference_check_function_value_escape(
            declared, value, context=context
        )

    @override
    def _class_interface_target_has_surface(self, interface_type: HirType) -> bool:
        """委托宿主判断 class interface surface。"""

        return self._host.call_inference_class_interface_target_has_surface(
            interface_type
        )

    @override
    def _infer_function(self, func: HirFunction) -> None:
        self._host.call_inference_infer_function(func)

    @override
    def _infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.call_inference_infer_storage_expr(expr, expected_type)

    @override
    def _interface_callable_label(self, func: HirFunction | None) -> str:
        return self._host.call_inference_interface_callable_label(func)

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        return self._host.call_inference_is_protocol_type(typ)

    @override
    def _is_variant_target(self, typ: HirType) -> bool:
        return self._host.call_inference_is_variant_target(typ)

    @override
    def _mark_deleted_ref_name(self, target: HirExpression) -> None:
        self._host.call_inference_mark_deleted_ref_name(target)

    @override
    def _resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        return self._host.call_inference_resolve_constructor(cls, class_name, expr)

    @override
    def _runtime_kw_unpack_overload_target(
        self,
        expr: HirCall,
        overloads: OverloadSetView[HirFunction] | OverloadSetView[HirNode] | None,
        display_name: str,
    ) -> HirFunction | None:
        return self._host.call_inference_runtime_kw_unpack_overload_target(
            expr, overloads, display_name
        )

    @override
    def _expand_runtime_kw_star_call_args_for_function(
        self, expr: HirCall, target: HirFunction, *, skip_self: bool = False
    ) -> None:
        self._host.call_inference_expand_runtime_kw_star_call_args(
            expr, target, skip_self=skip_self
        )

    def resolve_function_call(self, expr: HirCall) -> HirFunction | None:
        """解析名称调用。"""

        return self._resolve_function_call(expr)

    def resolve_module_attr_call(self, expr: HirCall) -> bool:
        """解析模块属性调用。"""

        return self._resolve_module_attr_call(expr)

    def resolve_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        """解析普通成员方法调用。"""

        return self._resolve_method_by_call(cls, method_name, call)

    def check_call_kwargs(self, func: HirFunction, call: HirCall) -> None:
        """检查调用关键字参数。"""

        self._check_call_kwargs(func, call)

    def coerce_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None:
        """转换调用位置参数。"""

        self._coerce_call_args(call, func, skip_self=skip_self)

    def complete_and_coerce_call_args(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
        closed_interface: bool = False,
    ) -> None:
        """补全并转换调用参数。"""

        self._complete_and_coerce_call_args(
            call, func, skip_self=skip_self, closed_interface=closed_interface
        )

    def callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """返回 callable 的有效参数。"""

        return self._callable_params(func, param_offset=param_offset)

    def coerce_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
    ) -> HirExpression:
        """转换单个 callable 参数。"""

        return self._coerce_argument_for_param(
            arg, param, generic_params=generic_params
        )

    def coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """转换通用调用参数表达式。"""

        return self._coerce_argument_expr(expr, expected_type)

    def function_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 duck 参数。"""

        return self._function_has_duck_params(func, skip_self=skip_self)

    def function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 class constraint 参数。"""

        return self._function_has_class_constraint_params(func, skip_self=skip_self)

    def monomorphize_class_constraint_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """按 class constraint 参数特化函数。"""

        return self._monomorphize_class_constraint_params(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
        )

    def monomorphize_duck_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """按 duck 参数特化函数。"""

        return self._monomorphize_duck_params(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
        )

    def monomorphize_union_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """按 union 参数特化函数。"""

        return self._monomorphize_union_params(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
        )

    def monomorphize_varargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        """按 varargs 参数特化函数。"""

        return self._monomorphize_varargs(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
            call_expr=call_expr,
        )

    def monomorphize_kwargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        """按 kwargs 参数特化函数。"""

        return self._monomorphize_kwargs(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
            call_expr=call_expr,
        )

    def infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """在可选 class owner 上推断函数实例。"""

        self._infer_function_with_owner_class(func, owner_class)

    def substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        """替换类型中的泛型参数。"""

        return self._substitute_type_args(typ, type_args)

    def bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None:
        """从实际类型绑定泛型参数。"""

        self._bind_generic_arg_types(
            annotation, actual, generic_names, type_args
        )

    def infer_generic_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> dict[str, HirType] | None:
        """从调用参数推断泛型实参。"""

        return self._infer_generic_args(
            func, args, kwargs, skip_self=skip_self
        )

    def monomorphize(
        self, func: HirFunction, type_args: Mapping[str, HirType]
    ) -> HirFunction | None:
        """按泛型实参创建函数单态化副本。"""

        return self._monomorphize(func, type_args)

    def substitute_type_object_exprs(
        self, node: _TransformNodeT, type_args: Mapping[str, HirType]
    ) -> _TransformNodeT:
        """替换节点中的 type-object 泛型表达式。"""

        return self._substitute_type_object_exprs(node, type_args)

    def function_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 kwargs 参数。"""

        return self._function_has_kwargs(func, skip_self=skip_self)

    def function_has_union_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 union 参数。"""

        return self._function_has_union_params(func, skip_self=skip_self)

    def function_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 varargs 参数。"""

        return self._function_has_varargs(func, skip_self=skip_self)

    def clear_inference_state(
        self, node: HirNode | Sequence[HirNode] | None
    ) -> None:
        """清理调用特化产生的推断状态。"""

        self._clear_inference_state(node)
