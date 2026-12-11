"""Declare full lowerer capabilities consumed by constructor-expression fragments."""

from collections.abc import Mapping, Sequence
from typing import Protocol, override

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirListLiteral,
    HirListType,
    HirNewExpr,
    HirRefExpr,
    HirSetLiteral,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVrefExpr,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.constructor_expression_contract import (
    DictLiteralMetadata,
    ListLiteralMetadata,
)
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.expression_helper_contract import (
    CallableStorageMetadata,
    NestedCallableAbis,
    OptionalCallableAbis,
)
from cyc.mir.expression_helper_host import ExpressionHelperHost
from cyc.mir.ir import MirFunction, MirVar
from cyc.mir.variant_contract import TypeObjectConstructorCase

__all__: list[str] = ["ConstructorExpressionHost"]

class ConstructorExpressionHost(ExpressionHelperHost, Protocol):
    """Declare capabilities consumed by constructor-expression fragments from the host lowerer."""

    def _lower_expr_with_callable_abi_context(
        self,
        expr: HirExpression,
        *,
        expected_type: HirType | None = None,
        allow_clean_callable: bool = True,
    ) -> ExpressionLoweringResult: ...
    def _literal_callable_storage_abi(
        self,
        expr: HirExpression,
        typ: HirType | None,
    ) -> CallableStorageAbi | None: ...
    def _tuple_literal_supports_clean_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type: HirType | None,
        tuple_elem_callable_abis: OptionalCallableAbis | None,
    ) -> bool: ...
    def _tuple_literal_supports_clean_list_elem_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type: HirType | None,
        tuple_elem_list_elem_callable_abis: OptionalCallableAbis | None,
    ) -> bool: ...
    def _tuple_literal_supports_clean_tuple_elem_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type: HirType | None,
        tuple_elem_tuple_elem_callable_abis: NestedCallableAbis | None,
    ) -> bool: ...
    def _tuple_literal_supports_clean_dict_value_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type: HirType | None,
        tuple_elem_dict_value_callable_abis: OptionalCallableAbis | None,
    ) -> bool: ...
    def _list_literal_elements_support_clean_tuple_callable_abis(
        self,
        expr: HirListLiteral,
        typ: HirType | None,
    ) -> bool: ...
    def _list_literal_elements_support_clean_tuple_list_elem_callable_abis(
        self,
        expr: HirListLiteral,
        typ: HirType | None,
    ) -> bool: ...
    def _list_literal_elements_support_clean_tuple_tuple_elem_callable_abis(
        self,
        expr: HirListLiteral,
        list_type: HirType | None,
    ) -> bool: ...
    def _list_literal_elements_support_clean_tuple_dict_value_callable_abis(
        self,
        expr: HirListLiteral,
        list_type: HirType | None,
    ) -> bool: ...
    def _dict_literal_values_support_clean_tuple_callable_abis(
        self,
        expr: HirDictLiteral,
        dict_type: HirType | None,
    ) -> bool: ...
    def _dict_literal_values_support_clean_tuple_list_elem_callable_abis(
        self,
        expr: HirDictLiteral,
        dict_type: HirType | None,
    ) -> bool: ...
    def _dict_literal_values_support_clean_tuple_tuple_elem_callable_abis(
        self,
        expr: HirDictLiteral,
        dict_type: HirType | None,
    ) -> bool: ...
    def _dict_literal_values_support_clean_tuple_dict_value_callable_abis(
        self,
        expr: HirDictLiteral,
        dict_type: HirType | None,
    ) -> bool: ...
    def _lower_tuple_literal(
        self, expr: HirTupleLiteral
    ) -> ExpressionLoweringResult: ...
    def _lower_list_literal(self, expr: HirListLiteral) -> ExpressionLoweringResult: ...
    def _lower_dict_literal(self, expr: HirDictLiteral) -> ExpressionLoweringResult: ...
    def _lower_set_literal(self, expr: HirSetLiteral) -> ExpressionLoweringResult: ...
    def _lower_array_constructor(
        self, expr: HirArrayConsExpr
    ) -> ExpressionLoweringResult: ...
    def _emit_array_element_store(
        self,
        array_var: MirVar,
        element_type: HirType,
        index: int,
        element_var: MirVar,
    ) -> None: ...
    def _lower_variant_constructor(
        self,
        expr: HirVariantConsExpr,
    ) -> ExpressionLoweringResult: ...
    def _lower_ref_constructor(self, expr: HirRefExpr) -> ExpressionLoweringResult: ...
    def _lower_cref_constructor(
        self, expr: HirCrefExpr
    ) -> ExpressionLoweringResult: ...
    def _lower_cref_load(self, expr: HirCrefLoadExpr) -> ExpressionLoweringResult: ...
    def _lower_vref_constructor(
        self, expr: HirVrefExpr
    ) -> ExpressionLoweringResult: ...
    def _lower_owned_type_object_vref(
        self,
        expr: HirVrefExpr,
        target_call: HirCall,
    ) -> tuple[MirVar, HirType | None]: ...
    def _emit_vref_construct(
        self,
        expr: HirVrefExpr,
        object_var: MirVar,
        actual_type: HirType | None,
    ) -> tuple[MirVar, HirType | None]: ...
    def _lower_unsafe_cast(
        self, expr: HirUnsafeCastExpr
    ) -> ExpressionLoweringResult: ...
    def _build_dict_literal_metadata(
        self,
        expr: HirDictLiteral,
        dict_type: HirDictType,
        *,
        force_legacy_callable: bool,
    ) -> DictLiteralMetadata: ...
    def _build_list_literal_metadata(
        self,
        expr: HirListLiteral,
        list_type: HirListType,
        *,
        force_legacy_callable: bool,
    ) -> ListLiteralMetadata: ...
    def _reconcile_dict_literal_metadata(
        self,
        metadata: DictLiteralMetadata,
        entries: list[tuple[MirVar, MirVar]],
        dict_type: HirDictType,
    ) -> None: ...
    def _reconcile_list_literal_metadata(
        self,
        metadata: ListLiteralMetadata,
        values: list[MirVar],
        list_type: HirListType,
    ) -> None: ...
    def _adjust_reference_base_addr(
        self,
        addr: MirVar,
        actual_type: HirType | None,
        expected_ref_type: HirType | None,
    ) -> MirVar: ...
    def _ref_like_address_value(
        self,
        addr: MirVar,
        ref_type: HirType | None,
    ) -> MirVar: ...
    def _vref_unsafe_cast_type_ids(
        self,
        target_inner_type: HirType | None,
    ) -> list[int]: ...
    def _force_legacy_callable_value_active(self) -> bool: ...
    def _lower_lvalue_addr(
        self,
        expression: HirExpression,
        *,
        use_narrowing: bool = True,
    ) -> MirVar: ...
    def _is_lowerable_lvalue_expr(self, expression: HirExpression) -> bool: ...
    def _lower_new_expr(self, expr: HirNewExpr) -> ExpressionLoweringResult: ...
    def _array_size(self, value_type: HirType | None) -> int: ...
    def _zero_value(
        self,
        function: MirFunction,
        value_type: HirType | None,
    ) -> MirVar: ...
    def _class_name_from_type(self, typ: HirType | None) -> str | None: ...
    def _is_subclass_name(self, cls_name: str, base_name: str) -> bool: ...
    def _type_id(self, typ: HirType | None) -> int: ...
    def _discard_class_cleanup_for_var(self, variable: MirVar) -> None: ...
    def _mark_clean_callable_storage_abi(
        self,
        result: MirVar,
        typ: HirType | None,
    ) -> None: ...
    def _mark_ref_inner_clean_callable_storage_abi(
        self,
        result: MirVar,
        ref_type: HirType | None,
    ) -> None: ...
    def _apply_ref_inner_callable_storage_abi(
        self,
        target: MirVar,
        target_type: HirType | None,
        ref_var: MirVar,
    ) -> None: ...
    def _apply_array_element_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        array_var: MirVar | None,
        array_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _list_element_callable_storage_abi(
        self,
        list_var: MirVar | None,
        list_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _dict_value_callable_storage_abi(
        self,
        dict_var: MirVar | None,
        dict_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _set_element_callable_storage_abi(
        self,
        set_var: MirVar | None,
        set_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _merge_callable_storage_metadata(
        self,
        projected_fields: Mapping[str, object],
        fallback_fields: Mapping[str, object],
    ) -> CallableStorageMetadata: ...
    def _project_list_element_callable_metadata(
        self,
        list_var: MirVar | None,
        list_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageMetadata: ...
    def _project_dict_value_callable_metadata(
        self,
        dict_var: MirVar | None,
        dict_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageMetadata: ...
    def _project_set_element_callable_metadata(
        self,
        set_var: MirVar | None,
        set_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageMetadata: ...
    def _project_tuple_element_callable_metadata(
        self,
        tuple_var: MirVar | None,
        index: int,
        tuple_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageMetadata: ...
    def _tuple_literal_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type: HirTupleType,
    ) -> OptionalCallableAbis: ...
    def _prepare_tuple_literal_metadata(
        self,
        expr: HirTupleLiteral,
        tuple_type: HirType | None,
        force_legacy_callable: bool,
    ) -> tuple[CallableStorageAbi | None, CallableStorageMetadata]: ...
    def _lower_tuple_literal_elements(
        self,
        expr: HirTupleLiteral,
        tuple_var: MirVar,
        tuple_storage_abi: CallableStorageAbi | None,
        tuple_metadata: CallableStorageMetadata,
    ) -> None: ...
    def _tuple_type_ref_inner_callable_abis_for_clean_signature(
        self,
        typ: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    @override
    def _list_elem_dict_value_callable_abi_for_clean_signature(
        self,
        typ: HirType | None,
    ) -> str | None: ...
    def _list_elem_dict_tuple_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(
        self,
        typ: HirType | None,
    ) -> NestedCallableAbis | None: ...
    def _list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(
        self,
        typ: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _set_elem_callable_abi_for_clean_signature(
        self,
        typ: HirType | None,
    ) -> str | None: ...
    def _expr_is_clean_callable_dict_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_list_names: set[str] | None = None,
    ) -> bool: ...
    @override
    def _list_value_matches_elem_list_callable_abi(
        self,
        value: MirVar,
        value_type: HirType | None,
    ) -> bool: ...
    def _value_matches_dict_value_list_callable_abi(
        self,
        value: MirVar,
        value_type: HirType | None,
    ) -> bool: ...
    def _register_type_object_constructor_table(
        self,
        *,
        target_name: str,
        cases: Sequence[TypeObjectConstructorCase],
    ) -> str: ...
    def _can_emit_interface_type_object_constructor_table_call(
        self,
        expr: HirCall,
        cases: Sequence[TypeObjectConstructorCase],
        table_symbol: str | None,
        *,
        owned_result: bool | None = None,
    ) -> bool: ...
    def _emit_interface_type_object_owned_constructor_local(
        self,
        expr: HirCall,
        type_object_value: MirVar,
        cases: Sequence[TypeObjectConstructorCase],
        table_symbol: str | None,
        result_type: HirType | None,
    ) -> tuple[MirVar, HirType]: ...
