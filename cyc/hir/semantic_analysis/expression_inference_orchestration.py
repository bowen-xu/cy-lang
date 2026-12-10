"""Expression inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from typing import ClassVar, Protocol, overload, override

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.diagnostics import DiagnosticSink
from cyc.hir.nodes import (
    HirBinOp,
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
    """声明 expression inference 所需的最小外部语义能力。"""

    _INTEGER_PRIMITIVE_WIDTHS: ClassVar[dict[PrimitiveKind, int]]
    _SIGNED_INTEGER_BY_WIDTH: ClassVar[dict[int, PrimitiveKind]]
    _UNSIGNED_INTEGER_BY_WIDTH: ClassVar[dict[int, PrimitiveKind]]

    @property
    def expression_inference_assigned(self) -> set[str]:
        """声明 expression inference 所需的 assigned 宿主能力。"""

        ...

    @expression_inference_assigned.setter
    def expression_inference_assigned(self, value: set[str]) -> None:
        """声明 expression inference 所需的 assigned 宿主能力。"""

        ...

    @property
    def expression_inference_current_class(self) -> HirClass | None:
        """声明 expression inference 所需的 current class 宿主能力。"""

        ...

    @expression_inference_current_class.setter
    def expression_inference_current_class(self, value: HirClass | None) -> None:
        """声明 expression inference 所需的 current class 宿主能力。"""

        ...

    @property
    def expression_inference_grounding(self) -> GroundingSpace:
        """声明 expression inference 所需的 grounding 宿主能力。"""

        ...

    @expression_inference_grounding.setter
    def expression_inference_grounding(self, value: GroundingSpace) -> None:
        """声明 expression inference 所需的 grounding 宿主能力。"""

        ...

    def expression_inference_type_error_cls(self) -> type[Exception]:
        """声明 expression inference 所需的 type error cls 宿主能力。"""

        ...

    def expression_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """声明 expression inference 所需的 check assignable 宿主能力。"""

        ...

    def expression_inference_check_hashable_runtime_type(
        self, typ: HirType, role: str
    ) -> None:
        """声明 expression inference 所需的 check hashable runtime type 宿主能力。"""

        ...

    def expression_inference_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """声明 expression inference 所需的 coerce cref rvalue 宿主能力。"""

        ...

    def expression_inference_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """声明 expression inference 所需的 coerce storage value 宿主能力。"""

        ...

    def expression_inference_infer_expr(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer expr 宿主能力。"""

        ...

    def expression_inference_infer_call_expr(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer call expr 宿主能力。"""

        ...

    def expression_inference_infer_array_cons_expr(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer array cons expr 宿主能力。"""

        ...

    def expression_inference_infer_attr_expr(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer attr expr 宿主能力。"""

        ...

    def expression_inference_infer_cref_expr(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer cref expr 宿主能力。"""

        ...

    def expression_inference_infer_cref_load_expr(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer cref load expr 宿主能力。"""

        ...

    def expression_inference_infer_dict_literal(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer dict literal 宿主能力。"""

        ...

    def expression_inference_infer_generic_class_cons_expr(
        self, expr: HirExpression
    ) -> None:
        """声明 expression inference 所需的 infer generic class cons expr 宿主能力。"""

        ...

    def expression_inference_infer_generic_class_type_object_expr(
        self, expr: HirExpression
    ) -> None:
        """声明 expression inference 所需的 infer generic class type object expr 宿主能力。"""

        ...

    def expression_inference_infer_list_literal(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer list literal 宿主能力。"""

        ...

    def expression_inference_infer_new_expr(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer new expr 宿主能力。"""

        ...

    def expression_inference_infer_ref_expr(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer ref expr 宿主能力。"""

        ...

    def expression_inference_infer_set_literal(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer set literal 宿主能力。"""

        ...

    def expression_inference_infer_subscript_expr(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer subscript expr 宿主能力。"""

        ...

    def expression_inference_infer_tuple_literal(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer tuple literal 宿主能力。"""

        ...

    def expression_inference_infer_unsafe_cast_expr(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer unsafe cast expr 宿主能力。"""

        ...

    def expression_inference_infer_var_decl(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer var decl 宿主能力。"""

        ...

    def expression_inference_infer_variant_cons_expr(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer variant cons expr 宿主能力。"""

        ...

    def expression_inference_infer_vref_expr(self, expr: HirExpression) -> None:
        """声明 expression inference 所需的 infer vref expr 宿主能力。"""

        ...

    def expression_inference_ensure_function_inferred(self, func: HirFunction) -> None:
        """声明 expression inference 所需的 ensure function inferred 宿主能力。"""

        ...

    def expression_inference_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """声明 expression inference 所需的 function effective return type 宿主能力。"""

        ...

    def expression_inference_is_class_interface_type(self, typ: HirType | None) -> bool:
        """声明 expression inference 所需的 is class interface type 宿主能力。"""

        ...

    def expression_inference_is_dict_view_type(self, typ: HirType | None) -> bool:
        """声明 expression inference 所需的 is dict view type 宿主能力。"""

        ...

    def expression_inference_match_narrowed_expr_type(
        self, expr: HirExpression
    ) -> HirType | None:
        """声明 expression inference 所需的 match narrowed expr type 宿主能力。"""

        ...

    def expression_inference_record_class_interface_runtime_target(
        self, interface_type: HirType
    ) -> None:
        """声明 expression inference 所需的 record class interface runtime target 宿主能力。"""

        ...

    def expression_inference_resolve_operator_overload(
        self, expr: HirBinOp
    ) -> HirFunction | None:
        """声明 expression inference 所需的 resolve operator overload 宿主能力。"""

        ...

    def expression_inference_sequence_item_type(
        self, return_type: HirType | None
    ) -> HirType:
        """声明 expression inference 所需的 sequence item type 宿主能力。"""

        ...

    def expression_inference_sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """声明 expression inference 所需的 sequence protocol methods 宿主能力。"""

        ...

    def expression_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """声明 expression inference 所需的 resolve type 宿主能力。"""

        ...

    def expression_inference_operator_method_name(self, op: str) -> str | None:
        """声明 expression inference 所需的 operator method name 宿主能力。"""

        ...


class ExpressionInferenceAnalyzer(ExpressionInferenceMixin):
    """拥有名称、literal、operator、reflection 与 slice 推断职责闭包。"""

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

    def infer_expr(self, expr: HirExpression) -> None:
        """推断表达式。"""

        self._infer_expr(expr)

    def infer_reflection_expr(
        self, expr: HirIsinstance | HirTypeExpr | HirHasattr
    ) -> None:
        """推断反射表达式。"""

        self._infer_reflection_expr(expr)

    def infer_name_ref_expr(self, expr: HirNameRef) -> None:
        """推断名称引用。"""

        self._infer_name_ref_expr(expr)

    def literal_type(self, expr: HirLiteral) -> HirType:
        """返回 literal 类型。"""

        return self._literal_type(expr)

    def unary_type(self, expr: HirUnaryOp) -> HirType:
        """返回 unary 类型。"""

        return self._unary_type(expr)

    def binop_type(self, expr: HirBinOp) -> HirType:
        """返回 binary operator 类型。"""

        return self._binop_type(expr)

    def pointer_binop_type(
        self, expr: HirBinOp, left_type: HirType, right_type: HirType
    ) -> HirType | None:
        """返回 pointer binary operator 类型。"""

        return self._pointer_binop_type(expr, left_type, right_type)

    def comparison_binop_type(
        self,
        expr: HirBinOp,
        left_type: HirType,
        right_type: HirType,
        left_kind: str,
        right_kind: str,
    ) -> HirType | None:
        """返回 comparison binary operator 类型。"""

        return self._comparison_binop_type(
            expr, left_type, right_type, left_kind, right_kind
        )

    def check_tuple_comparable(self, left: HirType, right: HirType) -> None:
        """检查 tuple 比较兼容性。"""

        self._check_tuple_comparable(left, right)

    def check_tuple_membership_comparable(
        self, value_type: HirType, tuple_type: HirTupleType
    ) -> None:
        """检查 tuple membership 兼容性。"""

        self._check_tuple_membership_comparable(value_type, tuple_type)

    def primitive_mod_result_kind(
        self, left: PrimitiveKind, right: PrimitiveKind
    ) -> PrimitiveKind | None:
        """返回 primitive 取模结果类型。"""

        return self._primitive_mod_result_kind(left, right)

    def is_exception_record_type(self, typ: HirType | None) -> bool:
        """判断 exception record 类型。"""

        return self._is_exception_record_type(typ)

    def kind_name(self, typ: HirType) -> str:
        """返回类型 kind 名称。"""

        return self._kind_name(typ)

    def redefined_var_type(self, decl: HirVarDecl) -> HirType | None:
        """解析重定义变量类型。"""

        return self._redefined_var_type(decl)

    def infer_slice(self, expr: HirSlice) -> None:
        """推断 slice。"""

        self._infer_slice(expr)

    def check_simple_slice_assignment(self, expr: HirSlice) -> None:
        """检查简单 slice assignment。"""

        self._check_simple_slice_assignment(expr)
