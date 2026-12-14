"""Expression inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from typing import ClassVar, Protocol, overload, override

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.diagnostics import DiagnosticSink
from cyc.hir.nodes import (
    HirBinOp,
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirHasattr,
    HirIsinstance,
    HirLiteral,
    HirNameRef,
    HirSlice,
    HirTupleType,
    HirType,
    HirTypeExpr,
    HirUnaryOp,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.expressions import ExpressionInferenceMixin

__all__ = ["ExpressionInferenceAnalyzer", "ExpressionInferenceHost"]


class ExpressionInferenceHost(Protocol):
    """Declare the minimal external semantic capabilities required for expression inference."""

    _INTEGER_PRIMITIVE_WIDTHS: ClassVar[dict[PrimitiveKind, int]]
    _SIGNED_INTEGER_BY_WIDTH: ClassVar[dict[int, PrimitiveKind]]
    _UNSIGNED_INTEGER_BY_WIDTH: ClassVar[dict[int, PrimitiveKind]]

    @property
    def expression_inference_assigned(self) -> set[str]:
        """Declare the assigned host capability required for expression inference."""

        ...

    @expression_inference_assigned.setter
    def expression_inference_assigned(self, value: set[str]) -> None:
        """Declare the assigned host capability required for expression inference."""

        ...

    @property
    def expression_inference_current_class(self) -> HirClass | None:
        """Declare the current class host capability required for expression inference."""

        ...

    @expression_inference_current_class.setter
    def expression_inference_current_class(self, value: HirClass | None) -> None:
        """Declare the current class host capability required for expression inference."""

        ...

    @property
    def expression_inference_classes(self) -> dict[str, HirClass]:
        """Declare the class table host capability required for expression inference."""

        ...

    @expression_inference_classes.setter
    def expression_inference_classes(self, value: dict[str, HirClass]) -> None:
        """Declare the class table host capability required for expression inference."""

        ...

    @property
    def expression_inference_grounding(self) -> GroundingSpace:
        """Declare the grounding host capability required for expression inference."""

        ...

    @expression_inference_grounding.setter
    def expression_inference_grounding(self, value: GroundingSpace) -> None:
        """Declare the grounding host capability required for expression inference."""

        ...

    def expression_inference_type_error_cls(self) -> type[Exception]:
        """Declare the type error cls host capability required for expression inference."""

        ...

    def expression_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Declare the check assignable host capability required for expression inference."""

        ...

    def expression_inference_check_hashable_runtime_type(
        self, typ: HirType, role: str
    ) -> None:
        """Declare the check hashable runtime type host capability required for expression inference."""

        ...

    def expression_inference_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """Declare the coerce cref rvalue host capability required for expression inference."""

        ...

    def expression_inference_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Declare the coerce storage value host capability required for expression inference."""

        ...

    def expression_inference_infer_expr(self, expr: HirExpression) -> None:
        """Declare the infer expr host capability required for expression inference."""

        ...

    def expression_inference_infer_call_expr(self, expr: HirExpression) -> None:
        """Declare the infer call expr host capability required for expression inference."""

        ...

    def expression_inference_infer_array_cons_expr(self, expr: HirExpression) -> None:
        """Declare the infer array cons expr host capability required for expression inference."""

        ...

    def expression_inference_infer_attr_expr(self, expr: HirExpression) -> None:
        """Declare the infer attr expr host capability required for expression inference."""

        ...

    def expression_inference_infer_cref_expr(self, expr: HirExpression) -> None:
        """Declare the infer cref expr host capability required for expression inference."""

        ...

    def expression_inference_infer_cref_load_expr(self, expr: HirExpression) -> None:
        """Declare the infer cref load expr host capability required for expression inference."""

        ...

    def expression_inference_infer_dict_literal(self, expr: HirExpression) -> None:
        """Declare the infer dict literal host capability required for expression inference."""

        ...

    def expression_inference_infer_generic_class_cons_expr(
        self, expr: HirExpression
    ) -> None:
        """Declare the infer generic class cons expr host capability required for expression inference."""

        ...

    def expression_inference_infer_generic_class_type_object_expr(
        self, expr: HirExpression
    ) -> None:
        """Declare the infer generic class type object expr host capability required for expression inference."""

        ...

    def expression_inference_infer_list_literal(self, expr: HirExpression) -> None:
        """Declare the infer list literal host capability required for expression inference."""

        ...

    def expression_inference_infer_new_expr(self, expr: HirExpression) -> None:
        """Declare the infer new expr host capability required for expression inference."""

        ...

    def expression_inference_infer_ref_expr(self, expr: HirExpression) -> None:
        """Declare the infer ref expr host capability required for expression inference."""

        ...

    def expression_inference_infer_set_literal(self, expr: HirExpression) -> None:
        """Declare the infer set literal host capability required for expression inference."""

        ...

    def expression_inference_infer_subscript_expr(self, expr: HirExpression) -> None:
        """Declare the infer subscript expr host capability required for expression inference."""

        ...

    def expression_inference_infer_tuple_literal(self, expr: HirExpression) -> None:
        """Declare the infer tuple literal host capability required for expression inference."""

        ...

    def expression_inference_infer_unsafe_cast_expr(self, expr: HirExpression) -> None:
        """Declare the infer unsafe cast expr host capability required for expression inference."""

        ...

    def expression_inference_infer_var_decl(self, expr: HirExpression) -> None:
        """Declare the infer var decl host capability required for expression inference."""

        ...

    def expression_inference_infer_variant_cons_expr(self, expr: HirExpression) -> None:
        """Declare the infer variant cons expr host capability required for expression inference."""

        ...

    def expression_inference_infer_vref_expr(self, expr: HirExpression) -> None:
        """Declare the infer vref expr host capability required for expression inference."""

        ...

    def expression_inference_ensure_function_inferred(self, func: HirFunction) -> None:
        """Declare the ensure function inferred host capability required for expression inference."""

        ...

    def expression_inference_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """Declare the function effective return type host capability required for expression inference."""

        ...

    def expression_inference_is_class_interface_type(self, typ: HirType | None) -> bool:
        """Declare the is class interface type host capability required for expression inference."""

        ...

    def expression_inference_is_dict_view_type(self, typ: HirType | None) -> bool:
        """Declare the is dict view type host capability required for expression inference."""

        ...

    def expression_inference_match_narrowed_expr_type(
        self, expr: HirExpression
    ) -> HirType | None:
        """Declare the match narrowed expr type host capability required for expression inference."""

        ...

    def expression_inference_record_class_interface_runtime_target(
        self, interface_type: HirType
    ) -> None:
        """Declare the record class interface runtime target host capability required for expression inference."""

        ...

    def expression_inference_resolve_operator_overload(
        self, expr: HirBinOp
    ) -> HirFunction | None:
        """Declare the resolve operator overload host capability required for expression inference."""

        ...

    def expression_inference_sequence_item_type(
        self, return_type: HirType | None
    ) -> HirType:
        """Declare the sequence item type host capability required for expression inference."""

        ...

    def expression_inference_sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Declare the sequence protocol methods host capability required for expression inference."""

        ...

    def expression_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Declare the resolve type host capability required for expression inference."""

        ...

    def expression_inference_operator_method_name(self, op: str) -> str | None:
        """Declare the operator method name host capability required for expression inference."""

        ...

    def expression_inference_monomorphize_class_method_call(
        self,
        method: HirFunction,
        call: HirCall,
        owner_class: HirClass,
    ) -> HirFunction:
        """Declare class method specialization required for expression inference."""

        ...


class ExpressionInferenceAnalyzer(ExpressionInferenceMixin):
    """Own the responsibility closure for name, literal, operator, reflection, and slice inference."""

    _BINOP_RESULT: ClassVar[dict[tuple[str, str], PrimitiveKind]] = {
        ("int64", "int64"): PrimitiveKind.INT64,
        ("int64", "float64"): PrimitiveKind.FLOAT64,
        ("float64", "int64"): PrimitiveKind.FLOAT64,
        ("float64", "float64"): PrimitiveKind.FLOAT64,
        ("bool", "bool"): PrimitiveKind.BOOL,
        ("str", "str"): PrimitiveKind.STR,
    }
    _host: ExpressionInferenceHost
    _type_error_cls: type[Exception]
    _diagnostic_sink: DiagnosticSink | None

    def __init__(
        self,
        host: ExpressionInferenceHost,
        *,
        diagnostic_sink: DiagnosticSink | None = None,
    ) -> None:
        self._host = host
        self._type_error_cls = host.expression_inference_type_error_cls()
        self._diagnostic_sink = diagnostic_sink

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        if self._diagnostic_sink is None:
            super()._infer_expr(expr)
            return
        with self._diagnostic_sink.push_span(expr.span):
            super()._infer_expr(expr)

    @property
    @override
    def _assigned(self) -> set[str]:
        return self._host.expression_inference_assigned

    @_assigned.setter
    def _assigned(self, value: set[str]) -> None:
        self._host.expression_inference_assigned = value

    @property
    @override
    def _current_class(self) -> HirClass | None:
        return self._host.expression_inference_current_class

    @_current_class.setter
    def _current_class(self, value: HirClass | None) -> None:
        self._host.expression_inference_current_class = value

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._host.expression_inference_classes

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._host.expression_inference_classes = value

    @property
    @override
    def _grounding(self) -> GroundingSpace:
        return self._host.expression_inference_grounding

    @_grounding.setter
    def _grounding(self, value: GroundingSpace) -> None:
        self._host.expression_inference_grounding = value

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.expression_inference_check_assignable(declared, inferred)

    @override
    def _check_hashable_runtime_type(self, t: HirType, role: str) -> None:
        self._host.expression_inference_check_hashable_runtime_type(t, role)

    @override
    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        return self._host.expression_inference_coerce_cref_rvalue(expr, expected_type)

    @override
    def _coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.expression_inference_coerce_storage_value(expr, expected_type)

    @override
    def _infer_call_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_call_expr(expr)

    @override
    def _infer_array_cons_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_array_cons_expr(expr)

    @override
    def _infer_attr_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_attr_expr(expr)

    @override
    def _infer_cref_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_cref_expr(expr)

    @override
    def _infer_cref_load_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_cref_load_expr(expr)

    @override
    def _infer_dict_literal(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_dict_literal(expr)

    @override
    def _infer_generic_class_cons_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_generic_class_cons_expr(expr)

    @override
    def _infer_generic_class_type_object_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_generic_class_type_object_expr(expr)

    @override
    def _infer_list_literal(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_list_literal(expr)

    @override
    def _infer_new_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_new_expr(expr)

    @override
    def _infer_ref_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_ref_expr(expr)

    @override
    def _infer_set_literal(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_set_literal(expr)

    @override
    def _infer_subscript_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_subscript_expr(expr)

    @override
    def _infer_tuple_literal(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_tuple_literal(expr)

    @override
    def _infer_unsafe_cast_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_unsafe_cast_expr(expr)

    @override
    def _infer_var_decl(self, decl: HirVarDecl) -> None:
        self._host.expression_inference_infer_var_decl(decl)

    @override
    def _infer_variant_cons_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_variant_cons_expr(expr)

    @override
    def _infer_vref_expr(self, expr: HirExpression) -> None:
        self._host.expression_inference_infer_vref_expr(expr)

    @override
    def _ensure_function_inferred(self, func: HirFunction) -> None:
        self._host.expression_inference_ensure_function_inferred(func)

    @override
    def _function_effective_return_type(self, func: HirFunction) -> HirType | None:
        return self._host.expression_inference_function_effective_return_type(func)

    @override
    def _is_class_interface_type(self, typ: HirType | None) -> bool:
        return self._host.expression_inference_is_class_interface_type(typ)

    @override
    def _is_dict_view_type(self, typ: HirType | None) -> bool:
        return self._host.expression_inference_is_dict_view_type(typ)

    @override
    def _match_narrowed_expr_type(self, expr: HirExpression) -> HirType | None:
        return self._host.expression_inference_match_narrowed_expr_type(expr)

    @override
    def _record_class_interface_runtime_target(self, interface_type: HirType) -> None:
        self._host.expression_inference_record_class_interface_runtime_target(
            interface_type
        )

    @override
    def _resolve_operator_overload(self, expr: HirBinOp) -> HirFunction | None:
        return self._host.expression_inference_resolve_operator_overload(expr)

    @override
    def _sequence_item_type(self, return_type: HirType | None) -> HirType:
        return self._host.expression_inference_sequence_item_type(return_type)

    @override
    def _sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        return self._host.expression_inference_sequence_protocol_methods(typ)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.expression_inference_resolve_type(typ)

    @override
    def _operator_method_name(self, op: str) -> str | None:
        return self._host.expression_inference_operator_method_name(op)

    @override
    def _monomorphize_protocol_method_call(
        self,
        method: HirFunction,
        call: HirCall,
        owner_class: HirClass,
    ) -> HirFunction:
        return self._host.expression_inference_monomorphize_class_method_call(
            method, call, owner_class
        )

    def infer_expr(self, expr: HirExpression) -> None:
        """Infer an expression."""

        self._infer_expr(expr)

    def infer_reflection_expr(
        self, expr: HirIsinstance | HirTypeExpr | HirHasattr
    ) -> None:
        """Infer a reflection expression."""

        self._infer_reflection_expr(expr)

    def infer_name_ref_expr(self, expr: HirNameRef) -> None:
        """Infer a name reference."""

        self._infer_name_ref_expr(expr)

    def literal_type(self, expr: HirLiteral) -> HirType:
        """Return the literal type."""

        return self._literal_type(expr)

    def unary_type(self, expr: HirUnaryOp) -> HirType:
        """Return the unary type."""

        return self._unary_type(expr)

    def binop_type(self, expr: HirBinOp) -> HirType:
        """Return the binary operator type."""

        return self._binop_type(expr)

    def pointer_binop_type(
        self, expr: HirBinOp, left_type: HirType, right_type: HirType
    ) -> HirType | None:
        """Return the pointer binary operator type."""

        return self._pointer_binop_type(expr, left_type, right_type)

    def comparison_binop_type(
        self,
        expr: HirBinOp,
        left_type: HirType,
        right_type: HirType,
        left_kind: str,
        right_kind: str,
    ) -> HirType | None:
        """Return the comparison binary operator type."""

        return self._comparison_binop_type(
            expr, left_type, right_type, left_kind, right_kind
        )

    def check_tuple_comparable(self, left: HirType, right: HirType) -> None:
        """Check tuple comparison compatibility."""

        self._check_tuple_comparable(left, right)

    def check_tuple_membership_comparable(
        self, value_type: HirType, tuple_type: HirTupleType
    ) -> None:
        """Check tuple membership compatibility."""

        self._check_tuple_membership_comparable(value_type, tuple_type)

    def primitive_mod_result_kind(
        self, left: PrimitiveKind, right: PrimitiveKind
    ) -> PrimitiveKind | None:
        """Return the primitive modulo result type."""

        return self._primitive_mod_result_kind(left, right)

    def is_exception_record_type(self, typ: HirType | None) -> bool:
        """Check whether a type is an exception record."""

        return self._is_exception_record_type(typ)

    def kind_name(self, typ: HirType) -> str:
        """Return the type kind name."""

        return self._kind_name(typ)

    def redefined_var_type(self, decl: HirVarDecl) -> HirType | None:
        """Resolve the type of a redefined variable."""

        return self._redefined_var_type(decl)

    def infer_slice(self, expr: HirSlice) -> None:
        """Infer a slice."""

        self._infer_slice(expr)

    def check_simple_slice_assignment(self, expr: HirSlice) -> None:
        """Check a simple slice assignment."""

        self._check_simple_slice_assignment(expr)
