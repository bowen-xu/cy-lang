"""Declare static host capabilities consumed by the call inference responsibility."""

from collections.abc import Sequence

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirGenericParam,
    HirNewExpr,
    HirNode,
    HirParam,
    HirType,
    HirVariantConsExpr,
)
from cyc.hir.scope_contract import OverloadSetView
from cyc.hir.semantic_analysis.semantic_inference_host import SemanticInferenceHostBase

__all__: list[str] = ["CallInferenceHost"]


class CallInferenceHost(SemanticInferenceHostBase):
    """Aggregate narrow collaboration boundaries for call inference without providing runtime implementations."""

    _type_error_cls: type[Exception]

    @property
    def _current_generic_params(self) -> list[HirGenericParam]: ...
    @_current_generic_params.setter
    def _current_generic_params(self, value: list[HirGenericParam]) -> None: ...

    def _bind_cref_argument(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression: ...
    def _box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr: ...
    def _check_destructor_call_boundary(
        self,
        target: HirFunction | None,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> None: ...
    def _check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None: ...
    def _coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression: ...
    def _coerce_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
    ) -> HirExpression: ...
    def _coerce_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None: ...
    def _coerce_closed_interface_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
        source_name: str,
        source_label: str,
    ) -> HirExpression: ...
    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression: ...
    def _coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression: ...
    def _coerce_type_object_value(
        self, expr: HirExpression, expected_type: HirType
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
    def _function_effective_return_type(self, func: HirFunction) -> HirType | None: ...
    def _check_function_value_runtime_escape(
        self, declared: HirType, value: HirExpression, *, context: str = "assignment"
    ) -> None: ...
    def _function_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool: ...
    def _function_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool: ...
    def _function_has_union_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool: ...
    def _function_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool: ...
    def _infer_function(self, func: HirFunction) -> None: ...
    def _infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression: ...
    def _interface_callable_label(self, func: HirFunction | None) -> str: ...
    def _is_protocol_type(self, typ: HirType) -> bool: ...
    def _is_variant_target(self, typ: HirType) -> bool: ...
    def _mark_deleted_ref_name(self, target: HirExpression) -> None: ...
    def _resolve_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None: ...
    def _resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None: ...
    def _runtime_kw_unpack_overload_target(
        self,
        expr: HirCall,
        overloads: OverloadSetView[HirFunction] | OverloadSetView[HirNode] | None,
        display_name: str,
    ) -> HirFunction | None: ...
    def _expand_runtime_kw_star_call_args_for_function(
        self, expr: HirCall, target: HirFunction, *, skip_self: bool = False
    ) -> None: ...
    def _clear_inference_state(
        self, node: HirNode | Sequence[HirNode] | None
    ) -> None: ...
