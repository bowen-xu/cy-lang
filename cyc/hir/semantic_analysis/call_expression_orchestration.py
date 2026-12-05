"""Call-expression responsibility closure owned outside TypeInferrer."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, overload, override

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassType,
    HirGenericClassTypeObjectExpr,
    HirGenericParam,
    HirMatchCase,
    HirModule,
    HirNewExpr,
    HirNode,
    HirParam,
    HirProtocol,
    HirStatement,
    HirType,
    HirUnresolvedType,
    HirVariantConsExpr,
    HirVariantType,
)
from cyc.hir.scope_contract import OverloadSetView
from cyc.hir.semantic_analysis.call_contract import GenericClassInstanceKey
from cyc.hir.semantic_analysis.call_expressions import CallExpressionInferenceMixin

__all__: list[str] = ["CallExpressionAnalyzer", "CallExpressionHost"]


class CallExpressionHost(Protocol):
    """声明 call-expression 所需的跨 feature 语义能力。"""

    @property
    def call_expression_module(self) -> HirModule | None:
        """返回当前推断模块。"""
        ...

    @call_expression_module.setter
    def call_expression_module(self, value: HirModule | None) -> None:
        """替换当前推断模块。"""
        ...

    @property
    def call_expression_classes(self) -> dict[str, HirClass]:
        """返回 class 索引。"""
        ...

    @call_expression_classes.setter
    def call_expression_classes(self, value: dict[str, HirClass]) -> None:
        """替换 class 索引。"""
        ...

    @property
    def call_expression_class_aliases(self) -> dict[str, HirClass]:
        """返回 class alias 索引。"""
        ...

    @call_expression_class_aliases.setter
    def call_expression_class_aliases(self, value: dict[str, HirClass]) -> None:
        """替换 class alias 索引。"""
        ...

    @property
    def call_expression_type_aliases(self) -> dict[str, HirType]:
        """返回 type alias 索引。"""
        ...

    @call_expression_type_aliases.setter
    def call_expression_type_aliases(self, value: dict[str, HirType]) -> None:
        """替换 type alias 索引。"""
        ...

    @property
    def call_expression_protocols(self) -> dict[str, HirProtocol]:
        """返回 protocol 索引。"""
        ...

    @call_expression_protocols.setter
    def call_expression_protocols(self, value: dict[str, HirProtocol]) -> None:
        """替换 protocol 索引。"""
        ...

    @property
    def call_expression_resolving_type_aliases(self) -> set[str]:
        """返回正在解析的 type alias 集合。"""
        ...

    @call_expression_resolving_type_aliases.setter
    def call_expression_resolving_type_aliases(self, value: set[str]) -> None:
        """替换正在解析的 type alias 集合。"""
        ...

    @property
    def call_expression_module_assigned(self) -> set[str]:
        """返回模块级确定赋值集合。"""
        ...

    @call_expression_module_assigned.setter
    def call_expression_module_assigned(self, value: set[str]) -> None:
        """替换模块级确定赋值集合。"""
        ...

    @property
    def call_expression_grounding(self) -> GroundingSpace:
        """返回当前模块的 grounding space。"""
        ...

    @call_expression_grounding.setter
    def call_expression_grounding(self, value: GroundingSpace) -> None:
        """替换当前模块的 grounding space。"""
        ...

    def call_expression_type_error_cls(self) -> type[Exception]:
        """返回类型错误类。"""
        ...

    def call_expression_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查类型赋值性。"""
        ...

    def call_expression_replace_class_bindings(
        self, classes: dict[str, HirClass]
    ) -> dict[str, HirClass]:
        """替换 class 绑定并返回原索引。"""
        ...

    def call_expression_infer_expr(self, expr: HirExpression) -> None:
        """推断子表达式。"""
        ...

    def call_expression_resolve_type(self, typ: HirType | None) -> HirType | None:
        """解析类型。"""
        ...

    @property
    def call_expression_allow_builtin_exception_constructor_call(self) -> bool:
        """声明 call-expression 所需的 allow builtin exception constructor call 宿主能力。"""
        ...

    @call_expression_allow_builtin_exception_constructor_call.setter
    def call_expression_allow_builtin_exception_constructor_call(
        self, value: bool
    ) -> None:
        """声明 call-expression 所需的 allow builtin exception constructor call 宿主能力。"""
        ...

    @property
    def call_expression_allow_destructor_exception_constructor_call(self) -> bool:
        """声明 call-expression 所需的 allow destructor exception constructor call 宿主能力。"""
        ...

    @call_expression_allow_destructor_exception_constructor_call.setter
    def call_expression_allow_destructor_exception_constructor_call(
        self, value: bool
    ) -> None:
        """声明 call-expression 所需的 allow destructor exception constructor call 宿主能力。"""
        ...

    @property
    def call_expression_assigned(self) -> set[str]:
        """声明 call-expression 所需的 assigned 宿主能力。"""
        ...

    @call_expression_assigned.setter
    def call_expression_assigned(self, value: set[str]) -> None:
        """声明 call-expression 所需的 assigned 宿主能力。"""
        ...

    @property
    def call_expression_current_generic_params(self) -> list[HirGenericParam]:
        """声明 call-expression 所需的 current generic params 宿主能力。"""
        ...

    @call_expression_current_generic_params.setter
    def call_expression_current_generic_params(
        self, value: list[HirGenericParam]
    ) -> None:
        """声明 call-expression 所需的 current generic params 宿主能力。"""
        ...

    @property
    def call_expression_destructor_local_constructor_receivers(self) -> set[str]:
        """声明 call-expression 所需的 destructor local constructor receivers 宿主能力。"""
        ...

    @call_expression_destructor_local_constructor_receivers.setter
    def call_expression_destructor_local_constructor_receivers(
        self, value: set[str]
    ) -> None:
        """声明 call-expression 所需的 destructor local constructor receivers 宿主能力。"""
        ...

    @property
    def call_expression_destructor_self_ref_receivers(self) -> set[str]:
        """声明 call-expression 所需的 destructor self ref receivers 宿主能力。"""
        ...

    @call_expression_destructor_self_ref_receivers.setter
    def call_expression_destructor_self_ref_receivers(self, value: set[str]) -> None:
        """声明 call-expression 所需的 destructor self ref receivers 宿主能力。"""
        ...

    @property
    def call_expression_generic_class_instances(
        self,
    ) -> dict[GenericClassInstanceKey, HirClass]:
        """声明 call-expression 所需的 generic class instances 宿主能力。"""
        ...

    @call_expression_generic_class_instances.setter
    def call_expression_generic_class_instances(
        self, value: dict[GenericClassInstanceKey, HirClass]
    ) -> None:
        """声明 call-expression 所需的 generic class instances 宿主能力。"""
        ...

    @property
    def call_expression_mono_instances(self) -> list[HirFunction]:
        """声明 call-expression 所需的 mono instances 宿主能力。"""
        ...

    @call_expression_mono_instances.setter
    def call_expression_mono_instances(self, value: list[HirFunction]) -> None:
        """声明 call-expression 所需的 mono instances 宿主能力。"""
        ...

    @property
    def call_expression_unpack_temp_counter(self) -> int:
        """声明 call-expression 所需的 unpack temp counter 宿主能力。"""
        ...

    @call_expression_unpack_temp_counter.setter
    def call_expression_unpack_temp_counter(self, value: int) -> None:
        """声明 call-expression 所需的 unpack temp counter 宿主能力。"""
        ...

    def call_expression_next_unpack_temp_counter(self) -> int:
        """声明 call-expression 所需的 next unpack temp counter 宿主能力。"""
        ...

    def call_expression_callable_runtime_param_type(
        self, param_type: HirType
    ) -> HirType:
        """声明 call-expression 所需的 callable runtime param type 宿主能力。"""
        ...

    def call_expression_callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """声明 call-expression 所需的 callable params 宿主能力。"""
        ...

    def call_expression_check_call_kwargs(
        self, func: HirFunction, call: HirCall
    ) -> None:
        """声明 call-expression 所需的 check call kwargs 宿主能力。"""
        ...

    def call_expression_check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """声明 call-expression 所需的 check explicit numeric conversion assignable 宿主能力。"""
        ...

    def call_expression_class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """声明 call-expression 所需的 class concrete method for requirement 宿主能力。"""
        ...

    def call_expression_class_field_types_for_attr_object(
        self, obj_type: HirType
    ) -> dict[str, HirType]:
        """声明 call-expression 所需的 class field types for attr object 宿主能力。"""
        ...

    def call_expression_class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """声明 call-expression 所需的 class hard requirement methods for type 宿主能力。"""
        ...

    def call_expression_class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """声明 call-expression 所需的 class interface methods for type 宿主能力。"""
        ...

    def call_expression_class_interface_runtime_bindings(
        self, interface_type: HirType
    ) -> dict[str, HirType]:
        """声明 call-expression 所需的 class interface runtime bindings 宿主能力。"""
        ...

    def call_expression_class_interface_type_name(
        self, typ: HirType | None
    ) -> str | None:
        """声明 call-expression 所需的 class interface type name 宿主能力。"""
        ...

    def call_expression_class_requirement_key(
        self, method: HirFunction
    ) -> tuple[object, ...]:
        """声明 call-expression 所需的 class requirement key 宿主能力。"""
        ...

    def call_expression_class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
        owner_base_name: str,
    ) -> HirFunction:
        """声明 call-expression 所需的 class runtime interface method 宿主能力。"""
        ...

    def call_expression_coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """声明 call-expression 所需的 coerce argument expr 宿主能力。"""
        ...

    def call_expression_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """声明 call-expression 所需的 coerce protocol value 宿主能力。"""
        ...

    def call_expression_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """声明 call-expression 所需的 coerce cref rvalue 宿主能力。"""
        ...

    def call_expression_complete_and_coerce_call_args(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
        closed_interface: bool = False,
    ) -> None:
        """声明 call-expression 所需的 complete and coerce call args 宿主能力。"""
        ...

    def call_expression_current_function_is_destructor(self) -> bool:
        """声明 call-expression 所需的 current function is destructor 宿主能力。"""
        ...

    def call_expression_check_function_value_runtime_escape(
        self, declared: HirType, value: HirExpression, *, context: str = "assignment"
    ) -> None:
        """声明 call-expression 所需的 check function value runtime escape 宿主能力。"""
        ...

    def call_expression_ensure_concrete_class(
        self, cls: HirClass, context: str
    ) -> None:
        """声明 call-expression 所需的 ensure concrete class 宿主能力。"""
        ...

    def call_expression_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """声明 call-expression 所需的 function effective return type 宿主能力。"""
        ...

    def call_expression_function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """声明 call-expression 所需的 function has class constraint params 宿主能力。"""
        ...

    def call_expression_function_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """声明 call-expression 所需的 function has duck params 宿主能力。"""
        ...

    def call_expression_function_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """声明 call-expression 所需的 function has kwargs 宿主能力。"""
        ...

    def call_expression_function_has_union_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """声明 call-expression 所需的 function has union params 宿主能力。"""
        ...

    def call_expression_function_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """声明 call-expression 所需的 function has varargs 宿主能力。"""
        ...

    def call_expression_infer_attr_expr(self, expr: HirExpression) -> None:
        """声明 call-expression 所需的 infer attr expr 宿主能力。"""
        ...

    def call_expression_infer_builtin_attr_call(self, expr: HirCall) -> bool:
        """声明 call-expression 所需的 infer builtin attr call 宿主能力。"""
        ...

    def call_expression_infer_builtin_name_call(self, expr: HirCall) -> bool:
        """声明 call-expression 所需的 infer builtin name call 宿主能力。"""
        ...

    def call_expression_infer_class(self, cls: HirClass) -> None:
        """声明 call-expression 所需的 infer class 宿主能力。"""
        ...

    def call_expression_infer_function(self, func: HirFunction) -> None:
        """声明 call-expression 所需的 infer function 宿主能力。"""
        ...

    def call_expression_infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """声明 call-expression 所需的 infer function with owner class 宿主能力。"""
        ...

    def call_expression_infer_generic_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> dict[str, HirType] | None:
        """声明 call-expression 所需的 infer generic args 宿主能力。"""
        ...

    def call_expression_is_class_interface_type(self, typ: HirType | None) -> bool:
        """声明 call-expression 所需的 is class interface type 宿主能力。"""
        ...

    def call_expression_is_exception_class(self, cls: HirClass) -> bool:
        """声明 call-expression 所需的 is exception class 宿主能力。"""
        ...

    def call_expression_is_protocol_type(self, typ: HirType) -> bool:
        """声明 call-expression 所需的 is protocol type 宿主能力。"""
        ...

    def call_expression_is_readonly_expr(self, expr: HirExpression) -> bool:
        """声明 call-expression 所需的 is readonly expr 宿主能力。"""
        ...

    def call_expression_monomorphize(
        self, func: HirFunction, type_args: Mapping[str, HirType]
    ) -> HirFunction | None:
        """声明 call-expression 所需的 monomorphize 宿主能力。"""
        ...

    def call_expression_monomorphize_class_constraint_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """声明 call-expression 所需的 monomorphize class constraint params 宿主能力。"""
        ...

    def call_expression_monomorphize_duck_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """声明 call-expression 所需的 monomorphize duck params 宿主能力。"""
        ...

    def call_expression_monomorphize_kwargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        """声明 call-expression 所需的 monomorphize kwargs 宿主能力。"""
        ...

    def call_expression_monomorphize_union_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """声明 call-expression 所需的 monomorphize union params 宿主能力。"""
        ...

    def call_expression_monomorphize_varargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        """声明 call-expression 所需的 monomorphize varargs 宿主能力。"""
        ...

    def call_expression_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """声明 call-expression 所需的 box variant expr 宿主能力。"""
        ...

    def call_expression_coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        """声明 call-expression 所需的 coerce selected ref like variant member 宿主能力。"""
        ...

    def call_expression_protocol_interface_methods(
        self, protocol_type: HirType
    ) -> list[HirFunction]:
        """声明 call-expression 所需的 protocol interface methods 宿主能力。"""
        ...

    def call_expression_protocol_runtime_key(self, protocol_type: HirType) -> str:
        """声明 call-expression 所需的 protocol runtime key 宿主能力。"""
        ...

    def call_expression_resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """声明 call-expression 所需的 resolve constructor 宿主能力。"""
        ...

    def call_expression_resolve_function_call(
        self, expr: HirCall
    ) -> HirFunction | None:
        """声明 call-expression 所需的 resolve function call 宿主能力。"""
        ...

    def call_expression_resolve_module_attr_call(self, expr: HirCall) -> bool:
        """声明 call-expression 所需的 resolve module attr call 宿主能力。"""
        ...

    def call_expression_resolve_variant_method_call(
        self, expr: HirCall, obj_type: HirType | None
    ) -> list[tuple[int, HirType, HirFunction]] | None:
        """声明 call-expression 所需的 resolve variant method call 宿主能力。"""
        ...

    def call_expression_select_variant_member(
        self, variant_type: HirType, value_type: HirType
    ) -> int | None:
        """声明 call-expression 所需的 select variant member 宿主能力。"""
        ...

    def call_expression_substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        """声明 call-expression 所需的 substitute type args 宿主能力。"""
        ...

    def call_expression_substitute_type_object_exprs[
        NodeT: (HirExpression, HirStatement)
    ](self, node: NodeT, type_args: Mapping[str, HirType]) -> NodeT:
        """声明 call-expression 所需的 substitute type object exprs 宿主能力。"""
        ...


class CallExpressionAnalyzer(CallExpressionInferenceMixin):
    """拥有调用分派、参数展开、方法、构造、泛型与析构边界闭包。"""

    _host: CallExpressionHost
    _type_error_cls: type[Exception]

    def __init__(self, host: CallExpressionHost) -> None:
        self._host = host
        self._type_error_cls = host.call_expression_type_error_cls()

    @property
    @override
    def _module(self) -> HirModule | None:
        return self._host.call_expression_module

    @_module.setter
    def _module(self, value: HirModule | None) -> None:
        self._host.call_expression_module = value

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._host.call_expression_classes

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._host.call_expression_classes = value

    @property
    @override
    def _class_aliases(self) -> dict[str, HirClass]:
        return self._host.call_expression_class_aliases

    @_class_aliases.setter
    def _class_aliases(self, value: dict[str, HirClass]) -> None:
        self._host.call_expression_class_aliases = value

    @property
    @override
    def _type_aliases(self) -> dict[str, HirType]:
        return self._host.call_expression_type_aliases

    @_type_aliases.setter
    def _type_aliases(self, value: dict[str, HirType]) -> None:
        self._host.call_expression_type_aliases = value

    @property
    @override
    def _protocols(self) -> dict[str, HirProtocol]:
        return self._host.call_expression_protocols

    @_protocols.setter
    def _protocols(self, value: dict[str, HirProtocol]) -> None:
        self._host.call_expression_protocols = value

    @property
    @override
    def _resolving_type_aliases(self) -> set[str]:
        return self._host.call_expression_resolving_type_aliases

    @_resolving_type_aliases.setter
    def _resolving_type_aliases(self, value: set[str]) -> None:
        self._host.call_expression_resolving_type_aliases = value

    @property
    @override
    def _module_assigned(self) -> set[str]:
        return self._host.call_expression_module_assigned

    @_module_assigned.setter
    def _module_assigned(self, value: set[str]) -> None:
        self._host.call_expression_module_assigned = value

    @property
    @override
    def _grounding(self) -> GroundingSpace:
        return self._host.call_expression_grounding

    @_grounding.setter
    def _grounding(self, value: GroundingSpace) -> None:
        self._host.call_expression_grounding = value

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.call_expression_check_assignable(declared, inferred)

    @override
    def _replace_class_bindings(
        self, classes: dict[str, HirClass]
    ) -> dict[str, HirClass]:
        return self._host.call_expression_replace_class_bindings(classes)

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.call_expression_infer_expr(expr)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.call_expression_resolve_type(typ)

    @property
    @override
    def _allow_builtin_exception_constructor_call(self) -> bool:
        return self._host.call_expression_allow_builtin_exception_constructor_call

    @_allow_builtin_exception_constructor_call.setter
    def _allow_builtin_exception_constructor_call(self, value: bool) -> None:
        self._host.call_expression_allow_builtin_exception_constructor_call = value

    @property
    @override
    def _allow_destructor_exception_constructor_call(self) -> bool:
        return self._host.call_expression_allow_destructor_exception_constructor_call

    @_allow_destructor_exception_constructor_call.setter
    def _allow_destructor_exception_constructor_call(self, value: bool) -> None:
        self._host.call_expression_allow_destructor_exception_constructor_call = value

    @property
    @override
    def _assigned(self) -> set[str]:
        return self._host.call_expression_assigned

    @_assigned.setter
    def _assigned(self, value: set[str]) -> None:
        self._host.call_expression_assigned = value

    @property
    @override
    def _current_generic_params(self) -> list[HirGenericParam]:
        return self._host.call_expression_current_generic_params

    @_current_generic_params.setter
    def _current_generic_params(self, value: list[HirGenericParam]) -> None:
        self._host.call_expression_current_generic_params = value

    @property
    @override
    def _destructor_local_constructor_receivers(self) -> set[str]:
        return self._host.call_expression_destructor_local_constructor_receivers

    @_destructor_local_constructor_receivers.setter
    def _destructor_local_constructor_receivers(self, value: set[str]) -> None:
        self._host.call_expression_destructor_local_constructor_receivers = value

    @property
    @override
    def _destructor_self_ref_receivers(self) -> set[str]:
        return self._host.call_expression_destructor_self_ref_receivers

    @_destructor_self_ref_receivers.setter
    def _destructor_self_ref_receivers(self, value: set[str]) -> None:
        self._host.call_expression_destructor_self_ref_receivers = value

    @property
    @override
    def _generic_class_instances(self) -> dict[GenericClassInstanceKey, HirClass]:
        return self._host.call_expression_generic_class_instances

    @_generic_class_instances.setter
    def _generic_class_instances(
        self, value: dict[GenericClassInstanceKey, HirClass]
    ) -> None:
        self._host.call_expression_generic_class_instances = value

    @property
    @override
    def _mono_instances(self) -> list[HirFunction]:
        return self._host.call_expression_mono_instances

    @_mono_instances.setter
    def _mono_instances(self, value: list[HirFunction]) -> None:
        self._host.call_expression_mono_instances = value

    @property
    @override
    def _unpack_temp_counter(self) -> int:
        return self._host.call_expression_unpack_temp_counter

    @_unpack_temp_counter.setter
    def _unpack_temp_counter(self, value: int) -> None:
        self._host.call_expression_unpack_temp_counter = value

    @override
    def _next_unpack_temp_counter(self) -> int:
        return self._host.call_expression_next_unpack_temp_counter()

    @override
    def _callable_runtime_param_type(self, param_type: HirType) -> HirType:
        return self._host.call_expression_callable_runtime_param_type(param_type)

    @override
    def _callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        return self._host.call_expression_callable_params(
            func, param_offset=param_offset
        )

    @override
    def _check_call_kwargs(self, func: HirFunction, call: HirCall) -> None:
        self._host.call_expression_check_call_kwargs(func, call)

    @override
    def _check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        self._host.call_expression_check_explicit_numeric_conversion_assignable(
            declared, inferred
        )

    @override
    def _class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        return self._host.call_expression_class_concrete_method_for_requirement(
            cls, requirement
        )

    @override
    def _class_field_types_for_attr_object(
        self, obj_type: HirType
    ) -> dict[str, HirType]:
        return self._host.call_expression_class_field_types_for_attr_object(obj_type)

    @override
    def _class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        return self._host.call_expression_class_hard_requirement_methods_for_type(
            interface_type
        )

    @override
    def _class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        return self._host.call_expression_class_interface_methods_for_type(
            interface_type
        )

    @override
    def _class_interface_runtime_bindings(
        self, interface_type: HirType
    ) -> dict[str, HirType]:
        return self._host.call_expression_class_interface_runtime_bindings(
            interface_type
        )

    @override
    def _class_interface_type_name(self, typ: HirType | None) -> str | None:
        return self._host.call_expression_class_interface_type_name(typ)

    @override
    def _class_requirement_key(self, method: HirFunction) -> tuple[object, ...]:
        return self._host.call_expression_class_requirement_key(method)

    @override
    def _class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
        owner_base_name: str,
    ) -> HirFunction:
        return self._host.call_expression_class_runtime_interface_method(
            method, bindings, interface_key, owner_base_name
        )

    @override
    def _coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.call_expression_coerce_argument_expr(expr, expected_type)

    @override
    def _coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        return self._host.call_expression_coerce_protocol_value(expected_type, expr)

    @override
    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        return self._host.call_expression_coerce_cref_rvalue(expr, expected_type)

    @override
    def _complete_and_coerce_call_args(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
        closed_interface: bool = False,
    ) -> None:
        self._host.call_expression_complete_and_coerce_call_args(
            call, func, skip_self=skip_self, closed_interface=closed_interface
        )

    @override
    def _current_function_is_destructor(self) -> bool:
        return self._host.call_expression_current_function_is_destructor()

    @override
    def _check_function_value_runtime_escape(
        self, declared: HirType, value: HirExpression, *, context: str = "assignment"
    ) -> None:
        self._host.call_expression_check_function_value_runtime_escape(
            declared, value, context=context
        )

    @override
    def _ensure_concrete_class(self, cls: HirClass, context: str) -> None:
        self._host.call_expression_ensure_concrete_class(cls, context)

    @override
    def _function_effective_return_type(self, func: HirFunction) -> HirType | None:
        return self._host.call_expression_function_effective_return_type(func)

    @override
    def _function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        return self._host.call_expression_function_has_class_constraint_params(
            func, skip_self=skip_self
        )

    @override
    def _function_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        return self._host.call_expression_function_has_duck_params(
            func, skip_self=skip_self
        )

    @override
    def _function_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        return self._host.call_expression_function_has_kwargs(func, skip_self=skip_self)

    @override
    def _function_has_union_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        return self._host.call_expression_function_has_union_params(
            func, skip_self=skip_self
        )

    @override
    def _function_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        return self._host.call_expression_function_has_varargs(
            func, skip_self=skip_self
        )

    @override
    def _infer_attr_expr(self, expr: HirExpression) -> None:
        self._host.call_expression_infer_attr_expr(expr)

    @override
    def _infer_builtin_attr_call(self, expr: HirCall) -> bool:
        return self._host.call_expression_infer_builtin_attr_call(expr)

    @override
    def _infer_builtin_name_call(self, expr: HirCall) -> bool:
        return self._host.call_expression_infer_builtin_name_call(expr)

    @override
    def _infer_class(self, cls: HirClass) -> None:
        self._host.call_expression_infer_class(cls)

    @override
    def _infer_function(self, func: HirFunction) -> None:
        self._host.call_expression_infer_function(func)

    @override
    def _infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        self._host.call_expression_infer_function_with_owner_class(func, owner_class)

    @override
    def _infer_generic_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> dict[str, HirType] | None:
        return self._host.call_expression_infer_generic_args(
            func, args, kwargs, skip_self=skip_self
        )

    @override
    def _is_class_interface_type(self, typ: HirType | None) -> bool:
        return self._host.call_expression_is_class_interface_type(typ)

    @override
    def _is_exception_class(self, cls: HirClass) -> bool:
        return self._host.call_expression_is_exception_class(cls)

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        return self._host.call_expression_is_protocol_type(typ)

    @override
    def _is_readonly_expr(self, expr: HirExpression) -> bool:
        return self._host.call_expression_is_readonly_expr(expr)

    @override
    def _monomorphize(
        self, func: HirFunction, type_args: Mapping[str, HirType]
    ) -> HirFunction | None:
        return self._host.call_expression_monomorphize(func, type_args)

    @override
    def _monomorphize_class_constraint_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        return self._host.call_expression_monomorphize_class_constraint_params(
            func, args, kwargs, skip_self=skip_self, owner_class=owner_class
        )

    @override
    def _monomorphize_duck_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        return self._host.call_expression_monomorphize_duck_params(
            func, args, kwargs, skip_self=skip_self, owner_class=owner_class
        )

    @override
    def _monomorphize_kwargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        return self._host.call_expression_monomorphize_kwargs(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
            call_expr=call_expr,
        )

    @override
    def _monomorphize_union_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        return self._host.call_expression_monomorphize_union_params(
            func, args, kwargs, skip_self=skip_self, owner_class=owner_class
        )

    @override
    def _monomorphize_varargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        return self._host.call_expression_monomorphize_varargs(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
            call_expr=call_expr,
        )

    @override
    def _box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        return self._host.call_expression_box_variant_expr(target_type, value)

    @override
    def _coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        self._host.call_expression_coerce_selected_ref_like_variant_member(expr)

    @override
    def _protocol_interface_methods(self, protocol_type: HirType) -> list[HirFunction]:
        return self._host.call_expression_protocol_interface_methods(protocol_type)

    @override
    def _protocol_runtime_key(self, protocol_type: HirType) -> str:
        return self._host.call_expression_protocol_runtime_key(protocol_type)

    @override
    def _resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        return self._host.call_expression_resolve_constructor(cls, class_name, expr)

    @override
    def _resolve_function_call(self, expr: HirCall) -> HirFunction | None:
        return self._host.call_expression_resolve_function_call(expr)

    @override
    def _resolve_module_attr_call(self, expr: HirCall) -> bool:
        return self._host.call_expression_resolve_module_attr_call(expr)

    @override
    def _resolve_variant_method_call(
        self, expr: HirCall, obj_type: HirType | None
    ) -> list[tuple[int, HirType, HirFunction]] | None:
        return self._host.call_expression_resolve_variant_method_call(expr, obj_type)

    @override
    def _select_variant_member(
        self, variant_type: HirType, value_type: HirType
    ) -> int | None:
        return self._host.call_expression_select_variant_member(
            variant_type, value_type
        )

    @override
    def _substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        return self._host.call_expression_substitute_type_args(typ, type_args)

    @override
    def _substitute_type_object_exprs[NodeT: (HirExpression, HirStatement)](
        self, node: NodeT, type_args: Mapping[str, HirType]
    ) -> NodeT:
        return self._host.call_expression_substitute_type_object_exprs(node, type_args)

    def infer_call_expr(self, expr: HirCall) -> None:
        """推断调用表达式。"""

        self._infer_call_expr(expr)

    def resolve_generic_class_type(self, typ: HirGenericClassType) -> HirUnresolvedType:
        """解析泛型 class 类型。"""

        return self._resolve_generic_class_type(typ)

    def complete_generic_class_type_args(
        self, target: HirClass, type_args: list[HirType]
    ) -> list[HirType]:
        """补全泛型 class 的默认类型参数。"""

        return self._complete_generic_class_type_args(target, type_args)

    def generic_class_instance_for_type(
        self,
        typ: HirGenericClassType,
        target: HirClass | None = None,
    ) -> HirClass:
        """返回泛型 class 类型对应的具体实例。"""

        return self._generic_class_instance_for_type(typ, target)

    def destructor_bound_names_in_match_case(self, case: HirMatchCase) -> set[str]:
        """收集析构函数 match case 绑定名称。"""

        return self._destructor_bound_names_in_match_case(case)

    def destructor_class_has_cleanup_risk(
        self, cls: HirClass, visiting: set[int]
    ) -> bool:
        """判断 class 是否携带析构 cleanup 风险。"""

        return self._destructor_class_has_cleanup_risk(cls, visiting)

    def destructor_constructor_call_is_static_no_unwind(
        self,
        target: HirClass,
        ctor: HirFunction | None,
        *,
        require_current_destructor: bool = True,
    ) -> bool:
        """判断析构上下文的构造调用是否静态无 unwind。"""

        return self._destructor_constructor_call_is_static_no_unwind(
            target,
            ctor,
            require_current_destructor=require_current_destructor,
        )

    def destructor_constructor_expr_class(self, expr: HirCall) -> HirClass | None:
        """返回析构上下文构造表达式的 class。"""

        return self._destructor_constructor_expr_class(expr)

    def destructor_expr_is_safe_local_constructor_field_receiver(
        self,
        expr: HirExpression | None,
        local_receivers: set[str],
    ) -> bool:
        """判断表达式是否为安全的局部构造对象字段 receiver。"""

        return self._destructor_expr_is_safe_local_constructor_field_receiver(
            expr, local_receivers
        )

    def check_destructor_call_boundary(
        self,
        target: HirFunction | None,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> None:
        """校验析构函数调用的异常边界。"""

        self._check_destructor_call_boundary(
            target,
            allow_self_method=allow_self_method,
            allow_self_field_method=allow_self_field_method,
            allow_local_constructor_method=allow_local_constructor_method,
        )

    def coerce_closed_interface_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
        source_name: str,
        source_label: str,
    ) -> HirExpression:
        """按参数 contract 转换 closed-interface 实参。"""

        return self._coerce_closed_interface_argument_for_param(
            arg,
            param,
            generic_params=generic_params,
            source_name=source_name,
            source_label=source_label,
        )

    def runtime_kw_unpack_overload_target(
        self,
        expr: HirCall,
        overloads: OverloadSetView[HirFunction] | OverloadSetView[HirNode] | None,
        display_name: str,
    ) -> HirFunction | None:
        """选择 runtime keyword-unpack 的 overload 目标。"""

        return self._runtime_kw_unpack_overload_target(expr, overloads, display_name)

    def expand_runtime_kw_star_call_args_for_function(
        self,
        expr: HirCall,
        target: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None:
        """展开函数调用的 runtime keyword-star 参数。"""

        self._expand_runtime_kw_star_call_args_for_function(
            expr, target, skip_self=skip_self
        )

    def infer_generic_class_cons_expr(self, expr: HirGenericClassConsExpr) -> None:
        """推断泛型 class 构造表达式。"""

        self._infer_generic_class_cons_expr(expr)

    def infer_generic_class_type_object_expr(
        self, expr: HirGenericClassTypeObjectExpr
    ) -> None:
        """推断泛型 class type-object 表达式。"""

        self._infer_generic_class_type_object_expr(expr)

    def expand_kw_star_call_args(self, expr: HirCall | HirGenericClassConsExpr) -> None:
        """展开静态 keyword-star 参数。"""

        self._expand_kw_star_call_args(expr)

    def single_constructor_candidate(self, target: HirClass) -> HirFunction | None:
        """返回唯一的构造函数候选。"""

        return self._single_constructor_candidate(target)

    def check_interface_call_args_closed_abi(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None:
        """校验 interface 调用实参的 closed ABI。"""

        self._check_interface_call_args_closed_abi(call, func, skip_self=skip_self)

    def interface_callable_label(self, func: HirFunction | None) -> str:
        """返回 interface callable 的诊断标签。"""

        return self._interface_callable_label(func)

    def box_closed_interface_variant_expr(
        self, expected: HirVariantType, arg: HirExpression
    ) -> HirExpression:
        """为 closed interface 装箱 variant 实参。"""

        return self._box_closed_interface_variant_expr(expected, arg)

    def closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        """返回 closed-interface 值不匹配诊断。"""

        return self._closed_interface_value_mismatch(expected, actual)

    def class_static_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """返回 class interface 的静态方法集合。"""

        return self._class_static_interface_methods_for_type(interface_type)
