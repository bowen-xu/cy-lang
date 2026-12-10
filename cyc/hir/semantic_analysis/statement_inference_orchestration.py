"""Statement inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from typing import Protocol, overload, override

from cyc.hir.candidate_outcomes import CandidateMismatch
from cyc.hir.diagnostics import DiagnosticSink
from cyc.hir.nodes import (
    HirAssign,
    HirClass,
    HirExpression,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirRaise,
    HirSlice,
    HirStatement,
    HirSubscript,
    HirTry,
    HirType,
    HirTypeAlias,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    HirWhile,
)
from cyc.hir.semantic_analysis.statements import StatementInferenceMixin

__all__ = ["StatementInferenceAnalyzer", "StatementInferenceHost"]


class StatementInferenceHost(Protocol):
    """声明 statement inference 所需的最小外部语义能力。"""

    @property
    def statement_inference_assigned(self) -> set[str]:
        """声明 statement inference 所需的 assigned 宿主能力。"""

        ...

    @statement_inference_assigned.setter
    def statement_inference_assigned(self, value: set[str]) -> None:
        """声明 statement inference 所需的 assigned 宿主能力。"""

        ...

    @property
    def statement_inference_classes(self) -> dict[str, HirClass]:
        """声明 statement inference 所需的 classes 宿主能力。"""

        ...

    @statement_inference_classes.setter
    def statement_inference_classes(self, value: dict[str, HirClass]) -> None:
        """声明 statement inference 所需的 classes 宿主能力。"""

        ...

    @property
    def statement_inference_current_function(self) -> HirFunction | None:
        """声明 statement inference 所需的 current function 宿主能力。"""

        ...

    @statement_inference_current_function.setter
    def statement_inference_current_function(self, value: HirFunction | None) -> None:
        """声明 statement inference 所需的 current function 宿主能力。"""

        ...

    @property
    def statement_inference_current_return_closed_abi(self) -> bool:
        """声明 statement inference 所需的 current return closed abi 宿主能力。"""

        ...

    @statement_inference_current_return_closed_abi.setter
    def statement_inference_current_return_closed_abi(self, value: bool) -> None:
        """声明 statement inference 所需的 current return closed abi 宿主能力。"""

        ...

    @property
    def statement_inference_current_return_constraint_type(self) -> HirType | None:
        """声明 statement inference 所需的 current return constraint type 宿主能力。"""

        ...

    @statement_inference_current_return_constraint_type.setter
    def statement_inference_current_return_constraint_type(
        self, value: HirType | None
    ) -> None:
        """声明 statement inference 所需的 current return constraint type 宿主能力。"""

        ...

    @property
    def statement_inference_current_return_type(self) -> HirType | None:
        """声明 statement inference 所需的 current return type 宿主能力。"""

        ...

    @statement_inference_current_return_type.setter
    def statement_inference_current_return_type(self, value: HirType | None) -> None:
        """声明 statement inference 所需的 current return type 宿主能力。"""

        ...

    @property
    def statement_inference_infer_current_return_type(self) -> bool:
        """声明 statement inference 所需的 infer current return type 宿主能力。"""

        ...

    @statement_inference_infer_current_return_type.setter
    def statement_inference_infer_current_return_type(self, value: bool) -> None:
        """声明 statement inference 所需的 infer current return type 宿主能力。"""

        ...

    @property
    def statement_inference_infer_current_return_none_seen(self) -> bool:
        """声明 statement inference 所需的 infer current return none seen 宿主能力。"""

        ...

    @statement_inference_infer_current_return_none_seen.setter
    def statement_inference_infer_current_return_none_seen(self, value: bool) -> None:
        """声明 statement inference 所需的 infer current return none seen 宿主能力。"""

        ...

    @property
    def statement_inference_match_narrowing_stack(self) -> list[dict[str, HirType]]:
        """声明 statement inference 所需的 match narrowing stack 宿主能力。"""

        ...

    @statement_inference_match_narrowing_stack.setter
    def statement_inference_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """声明 statement inference 所需的 match narrowing stack 宿主能力。"""

        ...

    def statement_inference_type_error_cls(self) -> type[Exception]:
        """声明 statement inference 所需的 type error cls 宿主能力。"""

        ...

    def statement_inference_box_closed_interface_variant_expr(
        self, expected: HirVariantType, arg: HirExpression
    ) -> HirExpression:
        """声明 statement inference 所需的 box closed interface variant expr 宿主能力。"""

        ...

    def statement_inference_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """声明 statement inference 所需的 box variant expr 宿主能力。"""

        ...

    def statement_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """声明 statement inference 所需的 check assignable 宿主能力。"""

        ...

    def statement_inference_check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 statement inference 协作者提供显式能力。"""

        ...

    def statement_inference_check_function_value_runtime_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        """声明 statement inference 所需的 check function value runtime escape 宿主能力。"""

        ...

    def statement_inference_check_protocol_return_value(
        self, protocol_type: HirType, expr: HirExpression
    ) -> None:
        """声明 statement inference 所需的 check protocol return value 宿主能力。"""

        ...

    def statement_inference_check_simple_slice_assignment(
        self, expr: HirSlice
    ) -> None:
        """声明 statement inference 所需的 check simple slice assignment 宿主能力。"""

        ...

    def statement_inference_check_writable_target(self, target: HirExpression) -> None:
        """声明 statement inference 所需的 check writable target 宿主能力。"""

        ...

    def statement_inference_closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        """声明 statement inference 所需的 closed interface value mismatch 宿主能力。"""

        ...

    def statement_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """声明 statement inference 所需的 coerce protocol value 宿主能力。"""

        ...

    def statement_inference_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """声明 statement inference 所需的 coerce storage value 宿主能力。"""

        ...

    def statement_inference_infer_expr(self, expr: HirExpression) -> None:
        """声明 statement inference 所需的 infer expr 宿主能力。"""

        ...

    def statement_inference_infer_for_stmt_flow(self, stmt: HirFor) -> None:
        """声明 statement inference 所需的 infer for stmt flow 宿主能力。"""

        ...

    def statement_inference_infer_function(self, func: HirFunction) -> None:
        """声明 statement inference 所需的 infer function 宿主能力。"""

        ...

    def statement_inference_infer_if_stmt(self, stmt: HirIf) -> None:
        """声明 statement inference 所需的 infer if stmt 宿主能力。"""

        ...

    def statement_inference_infer_match_stmt(self, stmt: HirMatch) -> None:
        """声明 statement inference 所需的 infer match stmt 宿主能力。"""

        ...

    def statement_inference_infer_raise_stmt(self, stmt: HirRaise) -> None:
        """声明 statement inference 所需的 infer raise stmt 宿主能力。"""

        ...

    def statement_inference_infer_slice(self, expr: HirSlice) -> None:
        """声明 statement inference 所需的 infer slice 宿主能力。"""

        ...

    def statement_inference_infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """声明 statement inference 所需的 infer storage expr 宿主能力。"""

        ...

    def statement_inference_infer_try_stmt(self, stmt: HirTry) -> None:
        """声明 statement inference 所需的 infer try stmt 宿主能力。"""

        ...

    def statement_inference_infer_var_decl(self, decl: HirVarDecl) -> None:
        """声明 statement inference 所需的 infer var decl 宿主能力。"""

        ...

    def statement_inference_infer_while_stmt(self, stmt: HirWhile) -> None:
        """声明 statement inference 所需的 infer while stmt 宿主能力。"""

        ...

    def statement_inference_interface_callable_label(
        self, func: HirFunction | None
    ) -> str:
        """声明 statement inference 所需的 interface callable label 宿主能力。"""

        ...

    def statement_inference_is_none_type(self, typ: HirType) -> bool:
        """声明 statement inference 所需的 is none type 宿主能力。"""

        ...

    def statement_inference_is_numeric_primitive_type(
        self, typ: HirType | None
    ) -> bool:
        """声明 statement inference 所需的 is numeric primitive type 宿主能力。"""

        ...

    def statement_inference_is_protocol_type(self, typ: HirType) -> bool:
        """声明 statement inference 所需的 is protocol type 宿主能力。"""

        ...

    def statement_inference_is_slice_type(self, typ: HirType | None) -> bool:
        """声明 statement inference 所需的 is slice type 宿主能力。"""

        ...

    def statement_inference_is_variant_target(self, typ: HirType) -> bool:
        """声明 statement inference 所需的 is variant target 宿主能力。"""

        ...

    def statement_inference_mark_deleted_ref_name(self, target: HirExpression) -> None:
        """声明 statement inference 所需的 mark deleted ref name 宿主能力。"""

        ...

    def statement_inference_mark_ref_reassigned(self, name: str) -> None:
        """声明 statement inference 所需的 mark ref reassigned 宿主能力。"""

        ...

    def statement_inference_normalize_lvalue_candidate(
        self, expr: HirExpression
    ) -> HirExpression:
        """声明 statement inference 所需的 normalize lvalue candidate 宿主能力。"""

        ...

    def statement_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """声明 statement inference 所需的 protocol storage type 宿主能力。"""

        ...

    def statement_inference_record_external_class_field(
        self, cls: HirClass, name: str, typ: HirType
    ) -> HirType:
        """声明 statement inference 所需的 record external class field 宿主能力。"""

        ...

    def statement_inference_resolve_class_assignment(self, stmt: HirAssign) -> None:
        """声明 statement inference 所需的 resolve class assignment 宿主能力。"""

        ...

    def statement_inference_resolve_sequence_setitem(
        self,
        obj_type: HirType,
        expr: HirSubscript,
        value: HirExpression,
    ) -> HirFunction | None:
        """声明 statement inference 所需的 resolve sequence setitem 宿主能力。"""

        ...

    def statement_inference_resolve_type_alias(self, alias: HirTypeAlias) -> None:
        """声明 statement inference 所需的 resolve type alias 宿主能力。"""

        ...

    def statement_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """声明 statement inference 所需的 resolve type 宿主能力。"""

        ...

    def statement_inference_set_inferred_return_none_seen(self, value: bool) -> None:
        """声明 statement inference 所需的 set inferred return none seen 宿主能力。"""

        ...

    def statement_inference_storage_type_context(self, typ: HirType) -> HirType:
        """声明 statement inference 所需的 storage type context 宿主能力。"""

        ...


class StatementInferenceAnalyzer(StatementInferenceMixin):
    """拥有 return、assignment、delete 与 statement dispatch 的职责闭包。"""

    _host: StatementInferenceHost
    _type_error_cls: type[Exception]
    _diagnostic_sink: DiagnosticSink | None

    def __init__(
        self,
        host: StatementInferenceHost,
        *,
        diagnostic_sink: DiagnosticSink | None = None,
    ) -> None:
        self._host = host
        self._type_error_cls = host.statement_inference_type_error_cls()
        self._diagnostic_sink = diagnostic_sink

    @override
    def _infer_stmt(self, stmt: HirStatement) -> None:
        if self._diagnostic_sink is None:
            super()._infer_stmt(stmt)
            return
        with self._diagnostic_sink.push_span(stmt.span):
            try:
                super()._infer_stmt(stmt)
            except CandidateMismatch as error:
                if not isinstance(error, self._type_error_cls):
                    raise
                self._diagnostic_sink.record_exception(
                    error,
                    stage="type_inference",
                    fallback_span=stmt.name_span or stmt.span,
                )
                if isinstance(stmt, HirVarDecl):
                    self._assigned.add(stmt.name)
                    if stmt.resolved_type is None and stmt.type_annotation is not None:
                        try:
                            stmt.resolved_type = self._resolve_type(stmt.type_annotation)
                        except CandidateMismatch as resolve_error:
                            if not isinstance(resolve_error, self._type_error_cls):
                                raise
                            self._diagnostic_sink.record_exception(
                                resolve_error,
                                stage="type_inference",
                                fallback_span=stmt.type_annotation.span or stmt.span,
                            )

    @property
    @override
    def _assigned(self) -> set[str]:
        return self._host.statement_inference_assigned

    @_assigned.setter
    def _assigned(self, value: set[str]) -> None:
        self._host.statement_inference_assigned = value

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        return self._host.statement_inference_classes

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._host.statement_inference_classes = value

    @property
    @override
    def _current_function(self) -> HirFunction | None:
        return self._host.statement_inference_current_function

    @_current_function.setter
    def _current_function(self, value: HirFunction | None) -> None:
        self._host.statement_inference_current_function = value

    @property
    @override
    def _current_return_closed_abi(self) -> bool:
        return self._host.statement_inference_current_return_closed_abi

    @_current_return_closed_abi.setter
    def _current_return_closed_abi(self, value: bool) -> None:
        self._host.statement_inference_current_return_closed_abi = value

    @property
    @override
    def _current_return_constraint_type(self) -> HirType | None:
        return self._host.statement_inference_current_return_constraint_type

    @_current_return_constraint_type.setter
    def _current_return_constraint_type(self, value: HirType | None) -> None:
        self._host.statement_inference_current_return_constraint_type = value

    @property
    @override
    def _current_return_type(self) -> HirType | None:
        return self._host.statement_inference_current_return_type

    @_current_return_type.setter
    def _current_return_type(self, value: HirType | None) -> None:
        self._host.statement_inference_current_return_type = value

    @property
    @override
    def _infer_current_return_type(self) -> bool:
        return self._host.statement_inference_infer_current_return_type

    @_infer_current_return_type.setter
    def _infer_current_return_type(self, value: bool) -> None:
        self._host.statement_inference_infer_current_return_type = value

    @property
    @override
    def _infer_current_return_none_seen(self) -> bool:
        return self._host.statement_inference_infer_current_return_none_seen

    @_infer_current_return_none_seen.setter
    def _infer_current_return_none_seen(self, value: bool) -> None:
        self._host.statement_inference_infer_current_return_none_seen = value

    @property
    @override
    def _match_narrowing_stack(self) -> list[dict[str, HirType]]:
        return self._host.statement_inference_match_narrowing_stack

    @_match_narrowing_stack.setter
    def _match_narrowing_stack(self, value: list[dict[str, HirType]]) -> None:
        self._host.statement_inference_match_narrowing_stack = value

    @override
    def _box_closed_interface_variant_expr(
        self, expected: HirVariantType, arg: HirExpression
    ) -> HirExpression:
        return self._host.statement_inference_box_closed_interface_variant_expr(
            expected, arg
        )

    @override
    def _box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        return self._host.statement_inference_box_variant_expr(target_type, value)

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.statement_inference_check_assignable(declared, inferred)

    @override
    def _check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        self._host.statement_inference_check_explicit_numeric_conversion_assignable(
            declared, inferred
        )

    @override
    def _check_function_value_runtime_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        self._host.statement_inference_check_function_value_runtime_escape(
            declared, value, context=context
        )

    @override
    def _check_protocol_return_value(
        self, protocol_type: HirType, expr: HirExpression
    ) -> None:
        self._host.statement_inference_check_protocol_return_value(protocol_type, expr)

    @override
    def _check_simple_slice_assignment(self, expr: HirSlice) -> None:
        self._host.statement_inference_check_simple_slice_assignment(expr)

    @override
    def _check_writable_target(self, target: HirExpression) -> None:
        self._host.statement_inference_check_writable_target(target)

    @override
    def _closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        return self._host.statement_inference_closed_interface_value_mismatch(
            expected, actual
        )

    @override
    def _coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        return self._host.statement_inference_coerce_protocol_value(expected_type, expr)

    @override
    def _coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.statement_inference_coerce_storage_value(expr, expected_type)

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.statement_inference_infer_expr(expr)

    @override
    def _infer_for_stmt_flow(self, stmt: HirFor) -> None:
        self._host.statement_inference_infer_for_stmt_flow(stmt)

    @override
    def _infer_function(self, func: HirFunction) -> None:
        self._host.statement_inference_infer_function(func)

    @override
    def _infer_if_stmt(self, stmt: HirIf) -> None:
        self._host.statement_inference_infer_if_stmt(stmt)

    @override
    def _infer_match_stmt(self, stmt: HirMatch) -> None:
        self._host.statement_inference_infer_match_stmt(stmt)

    @override
    def _infer_raise_stmt(self, stmt: HirRaise) -> None:
        self._host.statement_inference_infer_raise_stmt(stmt)

    @override
    def _infer_slice(self, expr: HirSlice) -> None:
        self._host.statement_inference_infer_slice(expr)

    @override
    def _infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.statement_inference_infer_storage_expr(expr, expected_type)

    @override
    def _infer_try_stmt(self, stmt: HirTry) -> None:
        self._host.statement_inference_infer_try_stmt(stmt)

    @override
    def _infer_var_decl(self, decl: HirVarDecl) -> None:
        self._host.statement_inference_infer_var_decl(decl)

    @override
    def _infer_while_stmt(self, stmt: HirWhile) -> None:
        self._host.statement_inference_infer_while_stmt(stmt)

    @override
    def _interface_callable_label(self, func: HirFunction | None) -> str:
        return self._host.statement_inference_interface_callable_label(func)

    @override
    def _is_none_type(self, typ: HirType) -> bool:
        return self._host.statement_inference_is_none_type(typ)

    @override
    def _is_numeric_primitive_type(self, typ: HirType | None) -> bool:
        return self._host.statement_inference_is_numeric_primitive_type(typ)

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        return self._host.statement_inference_is_protocol_type(typ)

    @override
    def _is_slice_type(self, typ: HirType | None) -> bool:
        return self._host.statement_inference_is_slice_type(typ)

    @override
    def _is_variant_target(self, typ: HirType) -> bool:
        return self._host.statement_inference_is_variant_target(typ)

    @override
    def _mark_deleted_ref_name(self, target: HirExpression) -> None:
        self._host.statement_inference_mark_deleted_ref_name(target)

    @override
    def _mark_ref_reassigned(self, name: str) -> None:
        self._host.statement_inference_mark_ref_reassigned(name)

    @override
    def _normalize_lvalue_candidate(self, expr: HirExpression) -> HirExpression:
        return self._host.statement_inference_normalize_lvalue_candidate(expr)

    @override
    def _protocol_storage_type(self, typ: HirType) -> HirType:
        return self._host.statement_inference_protocol_storage_type(typ)

    @override
    def _record_external_class_field(
        self, cls: HirClass, name: str, typ: HirType
    ) -> HirType:
        return self._host.statement_inference_record_external_class_field(cls, name, typ)

    @override
    def _resolve_class_assignment(self, stmt: HirAssign) -> None:
        self._host.statement_inference_resolve_class_assignment(stmt)

    @override
    def _resolve_sequence_setitem(
        self,
        obj_type: HirType,
        expr: HirSubscript,
        value: HirExpression,
    ) -> HirFunction | None:
        return self._host.statement_inference_resolve_sequence_setitem(
            obj_type, expr, value
        )

    @override
    def _resolve_type_alias(self, alias: HirTypeAlias) -> None:
        self._host.statement_inference_resolve_type_alias(alias)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.statement_inference_resolve_type(typ)

    @override
    def _set_inferred_return_none_seen(self, value: bool) -> None:
        self._host.statement_inference_set_inferred_return_none_seen(value)

    @override
    def _storage_type_context(self, typ: HirType) -> HirType:
        return self._host.statement_inference_storage_type_context(typ)

    def infer_stmt(self, stmt: HirStatement) -> None:
        """推断 statement。"""

        self._infer_stmt(stmt)
