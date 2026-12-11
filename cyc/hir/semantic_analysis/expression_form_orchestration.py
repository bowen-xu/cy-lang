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
    """Declare the minimal semantic capabilities required for expression-form inference."""

    @property
    def expression_form_classes(self) -> dict[str, HirClass]:
        """Return the class index."""
        ...

    @expression_form_classes.setter
    def expression_form_classes(self, value: dict[str, HirClass]) -> None:
        """Declare the classes host capability required for expression-form."""

        ...

    @property
    def expression_form_match_narrowing_stack(self) -> list[dict[str, HirType]]:
        """Return the match narrowing stack."""
        ...

    @expression_form_match_narrowing_stack.setter
    def expression_form_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """Declare the match narrowing stack host capability required for expression-form."""

        ...

    def expression_form_type_error_cls(self) -> type[Exception]:
        """Return the type error class."""
        ...

    def expression_form_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check type assignability."""
        ...

    def expression_form_check_hashable_runtime_type(
        self, typ: HirType, role: str
    ) -> None:
        """Check runtime hashability."""
        ...

    def expression_form_class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """Look up a class implementation of an interface requirement."""
        ...

    def expression_form_class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Return the hard interface requirement."""
        ...

    def expression_form_class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Return the interface method surface."""
        ...

    def expression_form_class_missing_associated_type_bindings(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[str]:
        """Return missing associated type bindings."""
        ...

    def expression_form_class_missing_interface_methods(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[HirFunction]:
        """Return missing interface methods."""
        ...

    def expression_form_class_satisfies_protocol_runtime(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """Check whether a class satisfies a runtime protocol."""
        ...

    def expression_form_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """Convert a cref rvalue."""
        ...

    def expression_form_coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        """Adjust a selected ref-like variant member."""
        ...

    def expression_form_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert a storage value."""
        ...

    def expression_form_ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        """Validate a class interface vref."""
        ...

    def expression_form_ensure_concrete_class(
        self, cls: HirClass, context: str
    ) -> None:
        """Validate that a class is instantiable."""
        ...

    def expression_form_ensure_function_inferred(self, func: HirFunction) -> None:
        """Ensure that the function has completed inference."""
        ...

    def expression_form_ensure_protocol_can_be_runtime_vref(
        self, protocol_type: HirType
    ) -> None:
        """Validate a protocol vref."""
        ...

    def expression_form_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """Return the effective return type of a function."""
        ...

    def expression_form_infer_class(self, cls: HirClass) -> None:
        """Infer the class."""
        ...

    def expression_form_infer_expr(self, expr: HirExpression) -> None:
        """Infer a subexpression."""
        ...

    def expression_form_infer_slice(self, expr: HirSlice) -> None:
        """Infer a slice."""
        ...

    def expression_form_is_class_interface_type(self, typ: HirType | None) -> bool:
        """Check whether a type is a class interface type."""
        ...

    def expression_form_is_except_binding_state_view_attr(self, expr: HirAttr) -> bool:
        """Check an exception binding state view attribute."""
        ...

    def expression_form_is_lvalue_expr(self, expr: HirExpression) -> bool:
        """Check whether an expression is an lvalue."""
        ...

    def expression_form_is_protocol_type(self, typ: HirType) -> bool:
        """Check whether a type is a protocol type."""
        ...

    def expression_form_is_slice_subscript(self, expr: HirSubscript) -> bool:
        """Check whether a subscript is a slice."""
        ...

    def expression_form_is_slice_type(self, typ: HirType | None) -> bool:
        """Check whether a type is a slice."""
        ...

    def expression_form_match_narrowed_expr_type(
        self, expr: HirExpression
    ) -> HirType | None:
        """Return the match narrowing type."""
        ...

    def expression_form_normalize_class_interface_target_type(
        self, typ: HirType
    ) -> HirType:
        """Normalize the class interface target."""
        ...

    def expression_form_normalize_lvalue_candidate(
        self, expr: HirExpression
    ) -> HirExpression:
        """Normalize the lvalue candidate."""
        ...

    def expression_form_resolve_array_size(self, size: object) -> int | str | None:
        """Resolve the array size."""
        ...

    def expression_form_resolve_sequence_getitem(
        self, obj_type: HirType, expr: HirSubscript
    ) -> HirFunction | None:
        """Resolve sequence getitem."""
        ...

    @overload
    def expression_form_resolve_type(self, typ: HirType) -> HirType:
        """Declare the resolve type host capability required by expression-form."""

        ...

    @overload
    def expression_form_resolve_type(self, typ: None) -> None:
        """Declare the resolve type host capability required by expression-form."""

        ...

    def expression_form_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Declare the resolve type host capability required by expression-form."""

        ...

    def expression_form_select_variant_member(
        self, variant_type: HirType, value_type: HirType
    ) -> int | None:
        """Select a variant member."""
        ...

    def expression_form_sequence_item_type(
        self, return_type: HirType | None
    ) -> HirType:
        """Resolve the sequence item type."""
        ...

    def expression_form_tuple_homogeneous_lvalue_type(
        self, typ: HirTupleType
    ) -> HirType | None:
        """Resolve the tuple homogeneous lvalue type."""
        ...

    def expression_form_tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        """Resolve the tuple iterator value type."""
        ...


class ExpressionFormAnalyzer(ExpressionFormInferenceMixin):
    """Own ref/cref/vref, attribute, subscript, literal, and variant expression closures."""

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
        """Infer the ref expression."""

        self._infer_ref_expr(expr)

    def infer_cref_expr(self, expr: HirCrefExpr) -> None:
        """Infer the cref expression."""

        self._infer_cref_expr(expr)

    def infer_cref_load_expr(self, expr: HirCrefLoadExpr) -> None:
        """Infer the cref load expression."""

        self._infer_cref_load_expr(expr)

    def infer_vref_expr(self, expr: HirVrefExpr) -> None:
        """Infer the vref expression."""

        self._infer_vref_expr(expr)

    def infer_unsafe_cast_expr(self, expr: HirUnsafeCastExpr) -> None:
        """Infer the unsafe cast expression."""

        self._infer_unsafe_cast_expr(expr)

    def infer_attr_expr(self, expr: HirAttr) -> None:
        """Infer the attribute expression."""

        self._infer_attr_expr(expr)

    def infer_subscript_expr(self, expr: HirSubscript) -> None:
        """Infer the subscript expression."""

        self._infer_subscript_expr(expr)

    def infer_array_cons_expr(self, expr: HirArrayConsExpr) -> None:
        """Infer the array constructor expression."""

        self._infer_array_cons_expr(expr)

    def infer_variant_cons_expr(self, expr: HirVariantConsExpr) -> None:
        """Infer the variant constructor expression."""

        self._infer_variant_cons_expr(expr)

    def infer_list_literal(self, expr: HirListLiteral) -> None:
        """Infer the list literal."""

        self._infer_list_literal(expr)

    def infer_tuple_literal(self, expr: HirTupleLiteral) -> None:
        """Infer the tuple literal."""

        self._infer_tuple_literal(expr)

    def infer_dict_literal(self, expr: HirDictLiteral) -> None:
        """Infer the dict literal."""

        self._infer_dict_literal(expr)

    def infer_set_literal(self, expr: HirSetLiteral) -> None:
        """Infer the set literal."""

        self._infer_set_literal(expr)

    def match_narrowed_expr_type(self, expr: HirExpression) -> HirType | None:
        """Query the match narrowing type."""

        return self._match_narrowed_expr_type(expr)

    def class_field_types_for_attr_object(
        self, obj_type: HirUnresolvedType
    ) -> dict[str, HirType]:
        """Return the class field type of the attribute receiver."""

        return self._class_field_types_for_attr_object(obj_type)
