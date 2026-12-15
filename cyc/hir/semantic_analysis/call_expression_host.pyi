"""Declare static host capabilities required by the call-expression inference responsibility."""

from collections.abc import Mapping

from cyc.hir.metadata import HirTypeObjectConstructorCase
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirGenericClassConsExpr,
    HirGenericClassType,
    HirGenericParam,
    HirNewExpr,
    HirNode,
    HirParam,
    HirStatement,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantConsExpr,
)
from cyc.hir.scope_contract import OverloadSetView, SemanticScopeView
from cyc.hir.semantic_analysis.call_contract import GenericClassInstanceKey
from cyc.hir.semantic_analysis.semantic_inference_host import (
    SemanticInferenceHostBase,
)

__all__: list[str] = ["CallExpressionInferenceMixinBase"]

class CallExpressionInferenceMixinBase(SemanticInferenceHostBase):
    """Declare host state and collaboration capabilities consumed by the call inference responsibility."""

    @property
    def _allow_builtin_exception_constructor_call(self) -> bool: ...
    @_allow_builtin_exception_constructor_call.setter
    def _allow_builtin_exception_constructor_call(self, value: bool) -> None: ...
    @property
    def _allow_destructor_exception_constructor_call(self) -> bool: ...
    @_allow_destructor_exception_constructor_call.setter
    def _allow_destructor_exception_constructor_call(self, value: bool) -> None: ...
    @property
    def _assigned(self) -> set[str]: ...
    @_assigned.setter
    def _assigned(self, value: set[str]) -> None: ...
    @property
    def _current_generic_params(self) -> list[HirGenericParam]: ...
    @_current_generic_params.setter
    def _current_generic_params(self, value: list[HirGenericParam]) -> None: ...
    @property
    def _destructor_local_constructor_receivers(self) -> set[str]: ...
    @_destructor_local_constructor_receivers.setter
    def _destructor_local_constructor_receivers(self, value: set[str]) -> None: ...
    @property
    def _destructor_self_ref_receivers(self) -> set[str]: ...
    @_destructor_self_ref_receivers.setter
    def _destructor_self_ref_receivers(self, value: set[str]) -> None: ...
    @property
    def _generic_class_instances(self) -> dict[GenericClassInstanceKey, HirClass]: ...
    @_generic_class_instances.setter
    def _generic_class_instances(
        self, value: dict[GenericClassInstanceKey, HirClass]
    ) -> None: ...
    @property
    def _mono_instances(self) -> list[HirFunction]: ...
    @_mono_instances.setter
    def _mono_instances(self, value: list[HirFunction]) -> None: ...
    _type_error_cls: type[Exception]
    @property
    def _unpack_temp_counter(self) -> int: ...
    @_unpack_temp_counter.setter
    def _unpack_temp_counter(self, value: int) -> None: ...
    def _next_unpack_temp_counter(self) -> int: ...

    def _callable_runtime_param_type(self, param_type: HirType) -> HirType: ...
    def _callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]: ...
    def _check_call_kwargs(self, func: HirFunction, call: HirCall) -> None: ...
    def _check_explicit_numeric_conversion_assignable(
        self,
        declared: HirType,
        inferred: HirType,
    ) -> None: ...
    def _check_hashable_runtime_type(self, t: HirType, role: str) -> None: ...
    def _check_interface_call_args_closed_abi(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None: ...
    def _class_concrete_method_for_requirement(
        self,
        cls: HirClass,
        requirement: HirFunction,
    ) -> HirFunction | None: ...
    def _class_staticmethod_owner(self, obj: HirExpression) -> HirClass | None: ...
    def _class_type_object_needs_witness_table(self, cls: HirClass) -> bool: ...
    def _class_field_types_for_attr_object(
        self, obj_type: HirType
    ) -> dict[str, HirType]: ...
    def _class_hard_requirement_methods_for_type(
        self,
        interface_type: HirType,
    ) -> list[HirFunction]: ...
    def _class_interface_methods_for_type(
        self,
        interface_type: HirType,
    ) -> list[HirFunction]: ...
    def _class_interface_runtime_bindings(
        self,
        interface_type: HirType,
    ) -> dict[str, HirType]: ...
    def _class_interface_type_name(self, typ: HirType | None) -> str | None: ...
    def _class_requirement_key(self, method: HirFunction) -> tuple[object, ...]: ...
    def _class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
        owner_base_name: str,
    ) -> HirFunction: ...
    def _coerce_argument_expr(
        self,
        expr: HirExpression,
        expected_type: HirType,
    ) -> HirExpression: ...
    def _coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression: ...
    def _coerce_cref_rvalue(
        self,
        expr: HirExpression,
        expected_type: HirType | None = None,
    ) -> HirExpression: ...
    def _complete_and_coerce_call_args(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
        closed_interface: bool = False,
    ) -> None: ...
    def _current_function_is_destructor(self) -> bool: ...
    def _check_function_value_runtime_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None: ...
    def _ensure_concrete_class(self, cls: HirClass, context: str) -> None: ...
    def _function_effective_return_type(self, func: HirFunction) -> HirType | None: ...
    def _function_has_class_constraint_params(
        self,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> bool: ...
    def _function_has_duck_params(
        self,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> bool: ...
    def _function_has_kwargs(
        self,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> bool: ...
    def _function_has_union_params(
        self,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> bool: ...
    def _function_has_varargs(
        self,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> bool: ...
    def _infer_attr_expr(self, expr: HirExpression) -> None: ...
    def _infer_builtin_attr_call(self, expr: HirCall) -> bool: ...
    def _infer_builtin_name_call(self, expr: HirCall) -> bool: ...
    def _infer_class(self, cls: HirClass) -> None: ...
    def _infer_function(self, func: HirFunction) -> None: ...
    def _infer_function_with_owner_class(
        self,
        func: HirFunction,
        owner_class: HirClass | None = None,
    ) -> None: ...
    def _infer_function_value_call_expr(
        self,
        expr: HirCall,
        func_type: HirFuncType,
    ) -> None: ...
    def _infer_generic_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> dict[str, HirType] | None: ...
    def _infer_nullary_ref_load(self, expr: HirCall) -> bool: ...
    def _infer_type_object_zero_call(self, expr: HirCall) -> bool: ...
    def _is_class_interface_type(self, typ: HirType | None) -> bool: ...
    def _is_exception_class(self, cls: HirClass) -> bool: ...
    def _is_protocol_type(self, typ: HirType) -> bool: ...
    def _is_readonly_expr(self, expr: HirExpression) -> bool: ...
    def _monomorphize(
        self,
        func: HirFunction,
        type_args: Mapping[str, HirType],
    ) -> HirFunction | None: ...
    def _monomorphize_generic_method_call(
        self,
        method: HirFunction,
        expr: HirCall,
        cls: HirClass,
        *,
        skip_self: bool = False,
    ) -> HirFunction: ...
    def _monomorphize_class_method_call(
        self,
        method: HirFunction,
        expr: HirCall,
        owner_class: HirClass,
        *,
        skip_self: bool,
    ) -> HirFunction: ...
    def _monomorphize_class_constraint_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None: ...
    def _monomorphize_duck_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None: ...
    def _monomorphize_kwargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None: ...
    def _monomorphize_union_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None: ...
    def _monomorphize_varargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None: ...
    def _box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr: ...
    def _coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None: ...
    def _protocol_interface_methods(
        self, protocol_type: HirType
    ) -> list[HirFunction]: ...
    def _protocol_runtime_key(self, protocol_type: HirType) -> str: ...
    def _resolve_constructor(
        self,
        cls: HirClass,
        class_name: str,
        expr: HirCall | HirNewExpr,
    ) -> HirFunction | None: ...
    def _resolve_function_call(self, expr: HirCall) -> HirFunction | None: ...
    def _resolve_module_attr_call(self, expr: HirCall) -> bool: ...
    def _resolve_variant_method_call(
        self,
        expr: HirCall,
        obj_type: HirType | None,
    ) -> list[tuple[int, HirType, HirFunction]] | None: ...
    def _select_variant_member(
        self,
        variant_type: HirType,
        value_type: HirType,
    ) -> int | None: ...
    def _substitute_type_args(
        self,
        typ: HirType,
        type_args: Mapping[str, HirType],
    ) -> HirType: ...
    def _substitute_type_object_exprs[NodeT: (HirExpression, HirStatement)](
        self,
        node: NodeT,
        type_args: Mapping[str, HirType],
    ) -> NodeT: ...
    def _check_destructor_call_boundary(
        self,
        target: HirFunction | None,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> None: ...
    def _class_name_call_target(self, expr: HirCall) -> HirClass | None: ...
    def _class_static_interface_methods_for_type(
        self,
        interface_type: HirType,
    ) -> list[HirFunction]: ...
    def _destructor_body_may_unwind(
        self,
        body: list[HirStatement],
        visiting: set[int],
    ) -> bool: ...
    def _destructor_body_uses_restricted_exception_boundary(
        self,
        body: list[HirStatement],
        visiting: set[int],
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> bool: ...
    def _destructor_call_crosses_restricted_boundary(
        self,
        target: HirFunction,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> bool: ...
    def _destructor_class_has_cleanup_risk(
        self,
        cls: HirClass,
        visiting: set[int],
    ) -> bool: ...
    def _destructor_call_uses_local_constructor_receiver(
        self,
        expr: HirCall,
        target: HirFunction | None,
    ) -> bool: ...
    def _destructor_call_uses_self_field_receiver(
        self,
        expr: HirCall,
        target: HirFunction | None,
    ) -> bool: ...
    def _destructor_call_uses_self_receiver(
        self,
        expr: HirCall,
        target: HirFunction | None,
    ) -> bool: ...
    def _destructor_constructor_call_is_static_no_unwind(
        self,
        target: HirClass,
        ctor: HirFunction | None,
        *,
        require_current_destructor: bool = True,
    ) -> bool: ...
    def _destructor_constructor_expr_class(self, expr: HirCall) -> HirClass | None: ...
    def _destructor_exception_propagating_target_is_supported(
        self,
        target: HirFunction,
        visiting: set[int],
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> bool: ...
    def _destructor_expr_may_unwind(
        self,
        expr: HirExpression | None,
        visiting: set[int],
    ) -> bool: ...
    def _destructor_expr_uses_restricted_exception_boundary(
        self,
        expr: HirExpression | None,
        visiting: set[int],
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> bool: ...
    def _destructor_instance_method_call_target(
        self,
        expr: HirCall,
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> tuple[HirFunction, bool, bool, bool] | None: ...
    def _destructor_raise_expr_uses_restricted_exception_boundary(
        self,
        expr: HirExpression | None,
        visiting: set[int],
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> bool: ...
    def _destructor_receiver_is_local_constructor_chain(
        self,
        expr: HirExpression | None,
    ) -> bool: ...
    def _destructor_receiver_is_scanned_local_constructor_chain(
        self,
        expr: HirExpression | None,
        local_receivers: set[str],
    ) -> bool: ...
    def _destructor_receiver_is_scanned_self_ref_receiver(
        self,
        expr: HirExpression | None,
        self_ref_receivers: set[str],
    ) -> bool: ...
    def _destructor_receiver_is_self_field_chain(
        self,
        expr: HirExpression | None,
    ) -> bool: ...
    def _destructor_receiver_is_self_ref_receiver(
        self,
        expr: HirExpression | None,
    ) -> bool: ...
    def _destructor_staticmethod_call_target(
        self, expr: HirCall
    ) -> HirFunction | None: ...
    def _destructor_stmt_may_unwind(
        self,
        stmt: HirStatement,
        visiting: set[int],
    ) -> bool: ...
    def _destructor_stmt_uses_restricted_exception_boundary(
        self,
        stmt: HirStatement,
        visiting: set[int],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> bool: ...
    def _destructor_target_is_static_no_unwind(
        self,
        target: HirFunction,
        visiting: set[int],
        *,
        allow_constructor: bool = False,
    ) -> bool: ...
    def _destructor_update_scanned_local_constructor_receiver(
        self,
        name: str,
        initializer: HirExpression | None,
        local_receivers: set[str],
    ) -> None: ...
    def _destructor_update_scanned_self_ref_receiver(
        self,
        name: str,
        initializer: HirExpression | None,
        self_ref_receivers: set[str],
    ) -> None: ...
    def _expand_kw_star_call_args(
        self,
        expr: HirCall | HirGenericClassConsExpr,
    ) -> None: ...
    def _make_call_unpack_temp(
        self, value: HirExpression, value_type: HirType
    ) -> HirVarDecl: ...
    def _expand_runtime_kw_star_call_args_for_function(
        self,
        expr: HirCall,
        target: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None: ...
    def _generic_bracket_subscript_fallback_index(
        self,
        class_name: str,
        type_args: list[HirType],
        *,
        scope: SemanticScopeView[HirNode, HirNode] | None = None,
    ) -> HirExpression: ...
    def _generic_class_instance_for_type(
        self,
        typ: HirGenericClassType,
        target: HirClass | None = None,
    ) -> HirClass: ...
    def _infer_attr_call_expr(self, expr: HirCall) -> None: ...
    def _infer_class_method_call(self, expr: HirCall, obj_type: HirType) -> None: ...
    def _infer_class_staticmethod_call(self, expr: HirCall) -> bool: ...
    def _infer_class_vref_method_call(
        self, expr: HirCall, interface_type: HirType
    ) -> bool: ...
    def _infer_constructor_call_expr(self, expr: HirCall, target: HirClass) -> None: ...
    def _infer_function_call_expr(self, expr: HirCall, target: HirFunction) -> None: ...
    def _infer_interface_type_object_staticmethod_call(self, expr: HirCall) -> bool: ...
    def _infer_name_call_expr(self, expr: HirCall) -> None: ...
    def _infer_protocol_vref_method_call(
        self,
        expr: HirCall,
        protocol_type: HirUnresolvedType,
    ) -> None: ...
    def _interface_type_object_constructor_cases(
        self,
        expr: HirCall,
    ) -> (
        tuple[HirTypeObjectConstructorCase[HirNode, HirNode, HirExpression], ...] | None
    ): ...
    def _runtime_kw_unpack_name_call_target(
        self,
        expr: HirCall,
        fallback: HirFunction,
    ) -> HirFunction: ...
    def _runtime_kw_unpack_overload_target(
        self,
        expr: HirCall,
        overloads: OverloadSetView[HirFunction] | OverloadSetView[HirNode] | None,
        display_name: str,
    ) -> HirFunction | None: ...
    def _static_keyword_unpack_literal(
        self,
        source: HirExpression,
    ) -> HirDictLiteral | None: ...
    def _select_interface_type_object_static_requirement(
        self,
        expr: HirCall,
        target_type: HirType,
        target_cls: HirClass,
    ) -> HirFunction | None: ...
    def _type_object_constructor_class(self, target: HirVarDecl) -> HirClass | None: ...
    def _type_object_expr_constructor_class(
        self,
        expr: HirExpression,
    ) -> HirClass | None: ...
    def _type_object_static_witness_class_bindings(self) -> dict[str, HirClass]: ...
    def _variant_type_object_constructor_cases(
        self,
        expr: HirCall,
    ) -> (
        tuple[HirTypeObjectConstructorCase[HirNode, HirNode, HirExpression], ...] | None
    ): ...
