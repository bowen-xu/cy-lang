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
    """Declare cross-feature semantic capabilities required by call-expression."""

    @property
    def call_expression_module(self) -> HirModule | None:
        """Return the current inferred module."""
        ...

    @call_expression_module.setter
    def call_expression_module(self, value: HirModule | None) -> None:
        """Replace the current inferred module."""
        ...

    @property
    def call_expression_classes(self) -> dict[str, HirClass]:
        """Return the class index."""
        ...

    @call_expression_classes.setter
    def call_expression_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index."""
        ...

    @property
    def call_expression_class_aliases(self) -> dict[str, HirClass]:
        """Return the class alias index."""
        ...

    @call_expression_class_aliases.setter
    def call_expression_class_aliases(self, value: dict[str, HirClass]) -> None:
        """Replace the class alias index."""
        ...

    @property
    def call_expression_type_aliases(self) -> dict[str, HirType]:
        """Return the type alias index."""
        ...

    @call_expression_type_aliases.setter
    def call_expression_type_aliases(self, value: dict[str, HirType]) -> None:
        """Replace the type alias index."""
        ...

    @property
    def call_expression_protocols(self) -> dict[str, HirProtocol]:
        """Return the protocol index."""
        ...

    @call_expression_protocols.setter
    def call_expression_protocols(self, value: dict[str, HirProtocol]) -> None:
        """Replace the protocol index."""
        ...

    @property
    def call_expression_resolving_type_aliases(self) -> set[str]:
        """Return the set of type aliases currently being resolved."""
        ...

    @call_expression_resolving_type_aliases.setter
    def call_expression_resolving_type_aliases(self, value: set[str]) -> None:
        """Replace the set of type aliases currently being resolved."""
        ...

    @property
    def call_expression_module_assigned(self) -> set[str]:
        """Return the module-level definite-assignment set."""
        ...

    @call_expression_module_assigned.setter
    def call_expression_module_assigned(self, value: set[str]) -> None:
        """Replace the module-level definite-assignment set."""
        ...

    @property
    def call_expression_grounding(self) -> GroundingSpace:
        """Return the grounding space of the current module."""
        ...

    @call_expression_grounding.setter
    def call_expression_grounding(self, value: GroundingSpace) -> None:
        """Replace the grounding space of the current module."""
        ...

    def call_expression_type_error_cls(self) -> type[Exception]:
        """Return the type error class."""
        ...

    def call_expression_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check type assignability."""
        ...

    def call_expression_replace_class_bindings(
        self, classes: dict[str, HirClass]
    ) -> dict[str, HirClass]:
        """Replace the class bindings and return the previous index."""
        ...

    def call_expression_infer_expr(self, expr: HirExpression) -> None:
        """Infer a subexpression."""
        ...

    def call_expression_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type."""
        ...

    @property
    def call_expression_allow_builtin_exception_constructor_call(self) -> bool:
        """Declare the allow builtin exception constructor call host capability required by call-expression."""
        ...

    @call_expression_allow_builtin_exception_constructor_call.setter
    def call_expression_allow_builtin_exception_constructor_call(
        self, value: bool
    ) -> None:
        """Declare the allow builtin exception constructor call host capability required by call-expression."""
        ...

    @property
    def call_expression_allow_destructor_exception_constructor_call(self) -> bool:
        """Declare the allow destructor exception constructor call host capability required by call-expression."""
        ...

    @call_expression_allow_destructor_exception_constructor_call.setter
    def call_expression_allow_destructor_exception_constructor_call(
        self, value: bool
    ) -> None:
        """Declare the allow destructor exception constructor call host capability required by call-expression."""
        ...

    @property
    def call_expression_assigned(self) -> set[str]:
        """Declare the assigned host capability required by call-expression."""
        ...

    @call_expression_assigned.setter
    def call_expression_assigned(self, value: set[str]) -> None:
        """Declare the assigned host capability required by call-expression."""
        ...

    @property
    def call_expression_current_generic_params(self) -> list[HirGenericParam]:
        """Declare the current generic params host capability required by call-expression."""
        ...

    @call_expression_current_generic_params.setter
    def call_expression_current_generic_params(
        self, value: list[HirGenericParam]
    ) -> None:
        """Declare the current generic params host capability required by call-expression."""
        ...

    @property
    def call_expression_destructor_local_constructor_receivers(self) -> set[str]:
        """Declare the destructor local constructor receivers host capability required by call-expression."""
        ...

    @call_expression_destructor_local_constructor_receivers.setter
    def call_expression_destructor_local_constructor_receivers(
        self, value: set[str]
    ) -> None:
        """Declare the destructor local constructor receivers host capability required by call-expression."""
        ...

    @property
    def call_expression_destructor_self_ref_receivers(self) -> set[str]:
        """Declare the destructor self ref receivers host capability required by call-expression."""
        ...

    @call_expression_destructor_self_ref_receivers.setter
    def call_expression_destructor_self_ref_receivers(self, value: set[str]) -> None:
        """Declare the destructor self ref receivers host capability required by call-expression."""
        ...

    @property
    def call_expression_generic_class_instances(
        self,
    ) -> dict[GenericClassInstanceKey, HirClass]:
        """Declare the generic class instances host capability required by call-expression."""
        ...

    @call_expression_generic_class_instances.setter
    def call_expression_generic_class_instances(
        self, value: dict[GenericClassInstanceKey, HirClass]
    ) -> None:
        """Declare the generic class instances host capability required for call-expression."""
        ...

    @property
    def call_expression_mono_instances(self) -> list[HirFunction]:
        """Declare the mono instances host capability required for call-expression."""
        ...

    @call_expression_mono_instances.setter
    def call_expression_mono_instances(self, value: list[HirFunction]) -> None:
        """Declare the mono instances host capability required for call-expression."""
        ...

    @property
    def call_expression_unpack_temp_counter(self) -> int:
        """Declare the unpack temp counter host capability required for call-expression."""
        ...

    @call_expression_unpack_temp_counter.setter
    def call_expression_unpack_temp_counter(self, value: int) -> None:
        """Declare the unpack temp counter host capability required for call-expression."""
        ...

    def call_expression_next_unpack_temp_counter(self) -> int:
        """Declare the next unpack temp counter host capability required for call-expression."""
        ...

    def call_expression_callable_runtime_param_type(
        self, param_type: HirType
    ) -> HirType:
        """Declare the callable runtime param type host capability required for call-expression."""
        ...

    def call_expression_callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """Declare the callable params host capability required for call-expression."""
        ...

    def call_expression_check_call_kwargs(
        self, func: HirFunction, call: HirCall
    ) -> None:
        """Declare the check call kwargs host capability required for call-expression."""
        ...

    def call_expression_check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Declare the check explicit numeric conversion assignable host capability required for call-expression."""
        ...

    def call_expression_class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """Declare the class concrete method for requirement host capability required for call-expression."""
        ...

    def call_expression_class_field_types_for_attr_object(
        self, obj_type: HirType
    ) -> dict[str, HirType]:
        """Declare the class field types for attr object host capability required for call-expression."""
        ...

    def call_expression_class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Declare the class hard requirement methods for type host capability required for call-expression."""
        ...

    def call_expression_class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Declare the class interface methods for type host capability required for call-expression."""
        ...

    def call_expression_class_interface_runtime_bindings(
        self, interface_type: HirType
    ) -> dict[str, HirType]:
        """Declare the class interface runtime bindings host capability required for call-expression."""
        ...

    def call_expression_class_interface_type_name(
        self, typ: HirType | None
    ) -> str | None:
        """Declare the class interface type name host capability required for call-expression."""
        ...

    def call_expression_class_requirement_key(
        self, method: HirFunction
    ) -> tuple[object, ...]:
        """Declare the class requirement key host capability required for call-expression."""
        ...

    def call_expression_class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
        owner_base_name: str,
    ) -> HirFunction:
        """Declare the class runtime interface method host capability required for call-expression."""
        ...

    def call_expression_coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Declare the coerce argument expr host capability required for call-expression."""
        ...

    def call_expression_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """Declare the coerce protocol value host capability required for call-expression."""
        ...

    def call_expression_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """Declare the coerce cref rvalue host capability required for call-expression."""
        ...

    def call_expression_complete_and_coerce_call_args(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
        closed_interface: bool = False,
    ) -> None:
        """Declare the complete and coerce call args host capability required for call-expression."""
        ...

    def call_expression_current_function_is_destructor(self) -> bool:
        """Declare the current function is destructor host capability required for call-expression."""
        ...

    def call_expression_check_function_value_runtime_escape(
        self, declared: HirType, value: HirExpression, *, context: str = "assignment"
    ) -> None:
        """Declare the check function value runtime escape host capability required for call-expression."""
        ...

    def call_expression_check_hashable_runtime_type(
        self, typ: HirType, role: str
    ) -> None:
        """Declare the hashable runtime type check capability required for call-expression."""
        ...

    def call_expression_ensure_concrete_class(
        self, cls: HirClass, context: str
    ) -> None:
        """Declare the ensure concrete class host capability required for call-expression."""
        ...

    def call_expression_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """Declare the function effective return type host capability required for call-expression."""
        ...

    def call_expression_function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Declare the function has class constraint params host capability required for call-expression."""
        ...

    def call_expression_function_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Declare the function has duck params host capability required for call-expression."""
        ...

    def call_expression_function_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Declare the function has kwargs host capability required for call-expression."""
        ...

    def call_expression_function_has_union_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Declare the function has union params host capability required for call-expression."""
        ...

    def call_expression_function_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Declare the function has varargs host capability required for call-expression."""
        ...

    def call_expression_infer_attr_expr(self, expr: HirExpression) -> None:
        """Declare the infer attr expr host capability required for call-expression."""
        ...

    def call_expression_infer_builtin_attr_call(self, expr: HirCall) -> bool:
        """Declare the infer builtin attr call host capability required for call-expression."""
        ...

    def call_expression_infer_builtin_name_call(self, expr: HirCall) -> bool:
        """Declare the infer builtin name call host capability required for call-expression."""
        ...

    def call_expression_infer_class(self, cls: HirClass) -> None:
        """Declare the infer class host capability required for call-expression."""
        ...

    def call_expression_infer_function(self, func: HirFunction) -> None:
        """Declare the infer function host capability required for call-expression."""
        ...

    def call_expression_infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """Declare the infer function with owner class host capability required for call-expression."""
        ...

    def call_expression_infer_generic_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> dict[str, HirType] | None:
        """Declare the infer generic args host capability required for call-expression."""
        ...

    def call_expression_is_class_interface_type(self, typ: HirType | None) -> bool:
        """Declare the is class interface type host capability required for call-expression."""
        ...

    def call_expression_is_exception_class(self, cls: HirClass) -> bool:
        """Declare the is exception class host capability required for call-expression."""
        ...

    def call_expression_is_protocol_type(self, typ: HirType) -> bool:
        """Declare the call-expression host capability for is protocol type."""
        ...

    def call_expression_is_readonly_expr(self, expr: HirExpression) -> bool:
        """Declare the call-expression host capability for is readonly expr."""
        ...

    def call_expression_monomorphize(
        self, func: HirFunction, type_args: Mapping[str, HirType]
    ) -> HirFunction | None:
        """Declare the call-expression host capability for monomorphize."""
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
        """Declare the call-expression host capability for monomorphize class constraint params."""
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
        """Declare the call-expression host capability for monomorphize duck params."""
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
        """Declare the call-expression host capability for monomorphize kwargs."""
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
        """Declare the call-expression host capability for monomorphize union params."""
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
        """Declare the call-expression host capability for monomorphize varargs."""
        ...

    def call_expression_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """Declare the call-expression host capability for box variant expr."""
        ...

    def call_expression_coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        """Declare the call-expression host capability for coerce selected ref like variant member."""
        ...

    def call_expression_protocol_interface_methods(
        self, protocol_type: HirType
    ) -> list[HirFunction]:
        """Declare the call-expression host capability for protocol interface methods."""
        ...

    def call_expression_protocol_runtime_key(self, protocol_type: HirType) -> str:
        """Declare the call-expression host capability for protocol runtime key."""
        ...

    def call_expression_resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """Declare the call-expression host capability for resolve constructor."""
        ...

    def call_expression_resolve_function_call(
        self, expr: HirCall
    ) -> HirFunction | None:
        """Declare the call-expression host capability for resolve function call."""
        ...

    def call_expression_resolve_module_attr_call(self, expr: HirCall) -> bool:
        """Declare the call-expression host capability for resolve module attr call."""
        ...

    def call_expression_resolve_variant_method_call(
        self, expr: HirCall, obj_type: HirType | None
    ) -> list[tuple[int, HirType, HirFunction]] | None:
        """Declare the call-expression host capability for resolve variant method call."""
        ...

    def call_expression_select_variant_member(
        self, variant_type: HirType, value_type: HirType
    ) -> int | None:
        """Declare the call-expression host capability for select variant member."""
        ...

    def call_expression_substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        """Declare the call-expression host capability for substitute type args."""
        ...

    def call_expression_substitute_type_object_exprs[
        NodeT: (HirExpression, HirStatement)
    ](self, node: NodeT, type_args: Mapping[str, HirType]) -> NodeT:
        """Declare the call-expression host capability for substitute type object exprs."""
        ...


class CallExpressionAnalyzer(CallExpressionInferenceMixin):
    """Own closures for call dispatch, argument unpacking, methods, construction, generics, and destructor boundaries."""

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
    def _check_hashable_runtime_type(self, t: HirType, role: str) -> None:
        self._host.call_expression_check_hashable_runtime_type(t, role)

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
        """Infer a call expression."""

        self._infer_call_expr(expr)

    def resolve_generic_class_type(self, typ: HirGenericClassType) -> HirUnresolvedType:
        """Resolve a generic class type."""

        return self._resolve_generic_class_type(typ)

    def complete_generic_class_type_args(
        self, target: HirClass, type_args: list[HirType]
    ) -> list[HirType]:
        """Fill in default type arguments for a generic class."""

        return self._complete_generic_class_type_args(target, type_args)

    def generic_class_instance_for_type(
        self,
        typ: HirGenericClassType,
        target: HirClass | None = None,
    ) -> HirClass:
        """Return the concrete instance for a generic class type."""

        return self._generic_class_instance_for_type(typ, target)

    def destructor_bound_names_in_match_case(self, case: HirMatchCase) -> set[str]:
        """Collect binding names from a destructor match case."""

        return self._destructor_bound_names_in_match_case(case)

    def destructor_class_has_cleanup_risk(
        self, cls: HirClass, visiting: set[int]
    ) -> bool:
        """Check whether a class carries destructor cleanup risk."""

        return self._destructor_class_has_cleanup_risk(cls, visiting)

    def destructor_constructor_call_is_static_no_unwind(
        self,
        target: HirClass,
        ctor: HirFunction | None,
        *,
        require_current_destructor: bool = True,
    ) -> bool:
        """Check whether a constructor call in a destructor context is statically unwind-free."""

        return self._destructor_constructor_call_is_static_no_unwind(
            target,
            ctor,
            require_current_destructor=require_current_destructor,
        )

    def destructor_constructor_expr_class(self, expr: HirCall) -> HirClass | None:
        """Return the class of a constructor expression in a destructor context."""

        return self._destructor_constructor_expr_class(expr)

    def destructor_expr_is_safe_local_constructor_field_receiver(
        self,
        expr: HirExpression | None,
        local_receivers: set[str],
    ) -> bool:
        """Check whether an expression is a safe field receiver on a locally constructed object."""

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
        """Validate the exception boundary for a destructor call."""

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
        """Convert a closed-interface argument according to the parameter contract."""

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
        """Select the overload target for runtime keyword-unpack."""

        return self._runtime_kw_unpack_overload_target(expr, overloads, display_name)

    def expand_runtime_kw_star_call_args_for_function(
        self,
        expr: HirCall,
        target: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None:
        """Unpack runtime keyword-star arguments for a function call."""

        self._expand_runtime_kw_star_call_args_for_function(
            expr, target, skip_self=skip_self
        )

    def infer_generic_class_cons_expr(self, expr: HirGenericClassConsExpr) -> None:
        """Infer a generic class constructor expression."""

        self._infer_generic_class_cons_expr(expr)

    def infer_generic_class_type_object_expr(
        self, expr: HirGenericClassTypeObjectExpr
    ) -> None:
        """Infer a generic class type-object expression."""

        self._infer_generic_class_type_object_expr(expr)

    def expand_kw_star_call_args(self, expr: HirCall | HirGenericClassConsExpr) -> None:
        """Unpack static keyword-star arguments."""

        self._expand_kw_star_call_args(expr)

    def monomorphize_class_method_call(
        self,
        method: HirFunction,
        expr: HirCall,
        owner_class: HirClass,
        *,
        skip_self: bool = True,
    ) -> HirFunction:
        """Specialize class-constraint, union, duck, and generic parameters on a class method."""

        return self._monomorphize_class_method_call(
            method, expr, owner_class, skip_self=skip_self
        )

    def single_constructor_candidate(self, target: HirClass) -> HirFunction | None:
        """Return the unique constructor candidate."""

        return self._single_constructor_candidate(target)

    def check_interface_call_args_closed_abi(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None:
        """Validate the closed ABI for interface call arguments."""

        self._check_interface_call_args_closed_abi(call, func, skip_self=skip_self)

    def interface_callable_label(self, func: HirFunction | None) -> str:
        """Return the diagnostic label for an interface callable."""

        return self._interface_callable_label(func)

    def box_closed_interface_variant_expr(
        self, expected: HirVariantType, arg: HirExpression
    ) -> HirExpression:
        """Box a variant argument for a closed interface."""

        return self._box_closed_interface_variant_expr(expected, arg)

    def closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        """Return the closed-interface value mismatch diagnostic."""

        return self._closed_interface_value_mismatch(expected, actual)

    def class_static_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Return the set of static methods for the class interface."""

        return self._class_static_interface_methods_for_type(interface_type)
