"""Declare static host capabilities consumed by expression-form inference fragments."""

from typing import override

from cyc.hir.nodes import (
    HirAttr,
    HirClass,
    HirExpression,
    HirFunction,
    HirSlice,
    HirSubscript,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVariantConsExpr,
)
from cyc.hir.semantic_analysis.type_check_host import TypeCheckMixinBase

__all__: list[str] = ["ExpressionFormInferenceHost"]


class ExpressionFormInferenceHost(TypeCheckMixinBase):
    """Aggregate narrow capability requirements of non-call expression forms on the full TypeInferrer."""

    @property
    def _match_narrowing_stack(self) -> list[dict[str, HirType]]: ...
    @_match_narrowing_stack.setter
    def _match_narrowing_stack(self, value: list[dict[str, HirType]]) -> None: ...

    @override
    def _class_concrete_method_for_requirement(
        self,
        cls: HirClass,
        requirement: HirFunction,
    ) -> HirFunction | None: ...
    @override
    def _class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]: ...
    def _class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]: ...
    def _class_missing_associated_type_bindings_for_interface(
        self,
        interface_type: HirType,
        actual_cls: HirClass,
    ) -> list[str]: ...
    def _class_missing_interface_methods_for_type(
        self,
        interface_type: HirType,
        actual_cls: HirClass,
    ) -> list[HirFunction]: ...
    def _class_satisfies_protocol_runtime(
        self,
        cls_type: HirUnresolvedType,
        protocol_type: HirType,
    ) -> bool: ...
    def _coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression: ...
    def _coerce_cref_rvalue(
        self,
        expr: HirExpression,
        expected_type: HirType | None = None,
    ) -> HirExpression: ...
    def _coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None: ...
    @override
    def _ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None: ...
    @override
    def _ensure_function_inferred(self, func: HirFunction) -> None: ...
    def _ensure_concrete_class(self, cls: HirClass, context: str) -> None: ...
    @override
    def _ensure_protocol_can_be_runtime_vref(
        self, protocol_type: HirType
    ) -> None: ...
    def _infer_slice(self, expr: HirSlice) -> None: ...
    def _function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None: ...
    @override
    def _infer_class(self, cls: HirClass) -> None: ...
    def _is_except_binding_state_view_attr(self, expr: HirAttr) -> bool: ...
    def _is_lvalue_expr(self, expr: HirExpression) -> bool: ...
    def _is_slice_subscript(self, expr: HirSubscript) -> bool: ...
    def _is_slice_type(self, typ: HirType | None) -> bool: ...
    @override
    def _normalize_class_interface_target_type(self, typ: HirType) -> HirType: ...
    def _normalize_lvalue_candidate(self, expr: HirExpression) -> HirExpression: ...
    @override
    def _resolve_array_size(self, size: object) -> int | str | None: ...
    def _resolve_sequence_getitem(
        self,
        obj_type: HirType,
        expr: HirSubscript,
    ) -> HirFunction | None: ...
    def _sequence_item_type(self, return_type: HirType | None) -> HirType: ...
    def _tuple_homogeneous_lvalue_type(
        self, typ: HirTupleType
    ) -> HirType | None: ...
    def _tuple_iter_value_type(self, typ: HirTupleType) -> HirType: ...
