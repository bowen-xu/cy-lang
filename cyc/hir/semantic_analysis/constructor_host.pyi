"""Declare static host capabilities consumed by the constructor inference fragment."""

from typing import override

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericParam,
    HirListType,
    HirNewExpr,
    HirParam,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.semantic_analysis.type_check_host import TypeCheckMixinBase

__all__: list[str] = ["ConstructorInferenceHost"]


class ConstructorInferenceHost(TypeCheckMixinBase):
    """Aggregate narrow capability requirements of constructor inference on the full TypeInferrer."""

    _type_error_cls: type[Exception]

    def _check_call_kwargs(self, func: HirFunction, call: HirCall) -> None: ...
    def _check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None: ...
    def _coerce_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
    ) -> HirExpression: ...
    def _ensure_concrete_class(self, cls: HirClass, context: str) -> None: ...
    def _expand_kw_star_call_args(
        self, expr: HirCall | HirGenericClassConsExpr
    ) -> None: ...
    def _expand_runtime_kw_star_call_args_for_function(
        self,
        expr: HirCall,
        target: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None: ...
    def _infer_and_coerce_storage_child(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression: ...
    def _infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None: ...
    def _infer_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> None: ...
    def _infer_placement_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> None: ...
    def _is_lvalue_expr(self, expr: HirExpression) -> bool: ...
    def _is_readonly_expr(self, expr: HirExpression) -> bool: ...
    def _function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool: ...
    def _list_iterator_type(self, list_type: HirListType) -> HirUnresolvedType: ...
    def _monomorphize_class_constraint_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None: ...
    def _resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None: ...
    @override
    def _resolve_array_size(self, size: object) -> int | str | None: ...
    def _single_constructor_candidate(self, target: HirClass) -> HirFunction | None: ...
    def _storage_type_context(self, typ: HirType) -> HirType: ...
