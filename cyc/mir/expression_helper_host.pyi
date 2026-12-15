"""Declare full lowerer capabilities consumed by expression helper fragments."""

from collections.abc import Mapping
from typing import Protocol, overload

from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirFunction,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.expression_helper_contract import (
    CallableStorageMetadata,
    NestedCallableAbis,
    OptionalCallableAbis,
)
from cyc.mir.ir import MirBasicBlock, MirFunction, MirVar

__all__: list[str] = ["ExpressionHelperHost"]

class ExpressionHelperHost(Protocol):
    """Provide host capabilities for expression helpers for static checking."""

    @property
    def _current_func(self) -> MirFunction: ...
    @_current_func.setter
    def _current_func(self, value: MirFunction) -> None: ...
    @property
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...
    @property
    def _var_map(self) -> dict[str, MirVar]: ...
    @_var_map.setter
    def _var_map(self, value: dict[str, MirVar]) -> None: ...
    @property
    def _class_fields(self) -> dict[str, dict[str, int]]: ...
    @_class_fields.setter
    def _class_fields(self, value: dict[str, dict[str, int]]) -> None: ...
    @property
    def _classes(self) -> dict[str, HirClass]: ...
    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None: ...
    @property
    def _cleanup_vars(self) -> list[CleanupEntry]: ...
    @_cleanup_vars.setter
    def _cleanup_vars(self, value: list[CleanupEntry]) -> None: ...
    @property
    def _expected_clean_callable_type_stack(self) -> list[HirType | None]: ...
    @_expected_clean_callable_type_stack.setter
    def _expected_clean_callable_type_stack(
        self, value: list[HirType | None]
    ) -> None: ...
    @property
    def _expected_clean_container_type_stack(self) -> list[HirType]: ...
    @_expected_clean_container_type_stack.setter
    def _expected_clean_container_type_stack(
        self, value: list[HirType]
    ) -> None: ...
    @property
    def _expected_tuple_elem_callable_abis_stack(
        self,
    ) -> list[OptionalCallableAbis]: ...
    @_expected_tuple_elem_callable_abis_stack.setter
    def _expected_tuple_elem_callable_abis_stack(
        self, value: list[OptionalCallableAbis]
    ) -> None: ...
    @property
    def _force_legacy_callable_value_stack(self) -> list[bool]: ...
    @_force_legacy_callable_value_stack.setter
    def _force_legacy_callable_value_stack(
        self, value: list[bool]
    ) -> None: ...

    @overload
    def _canonical_type(self, typ: None) -> None: ...
    @overload
    def _canonical_type(self, typ: HirType) -> HirType: ...
    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _lower_expr(self, expression: HirExpression) -> ExpressionLoweringResult: ...
    def _callable_target_can_use_clean_abi(
        self,
        target: HirFunction | None,
    ) -> bool: ...
    def _expr_is_clean_callable_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
    ) -> bool: ...
    def _expr_storage_type_hint(self, expr: HirExpression) -> HirType | None: ...
    def _make_const_0(self, function: MirFunction) -> MirVar: ...
    def _list_value_matches_elem_list_callable_abi(
        self, value: MirVar, value_type: HirType | None
    ) -> bool: ...
    def _slice_field_idx(
        self, obj: HirExpression, field_name: str
    ) -> int | None: ...
    def _exception_record_field_idx(
        self, obj: HirExpression, field_name: str
    ) -> int | None: ...
    def _class_hint_for_expr(self, expr: HirExpression) -> str | None: ...
    def _list_elem_dict_value_callable_abi_for_clean_signature(
        self, typ: HirType | None
    ) -> str | None: ...
    def _function_returns_clean_callable_value(self, func: HirFunction) -> bool: ...
    def _function_returns_clean_callable_list_value(
        self,
        func: HirFunction,
    ) -> bool: ...
    def _function_returns_clean_callable_dict_value(
        self,
        func: HirFunction,
    ) -> bool: ...
    def _function_returns_clean_callable_set_value(
        self,
        func: HirFunction,
    ) -> bool: ...
    def _function_returns_clean_callable_tuple_value(
        self,
        func: HirFunction,
    ) -> bool: ...
    def _function_returns_clean_callable_array_value(
        self,
        func: HirFunction,
    ) -> bool: ...
    def _function_returns_clean_ref_callable_storage_value(
        self,
        func: HirFunction,
    ) -> bool: ...
    def _tuple_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _type_contains_runtime_callable_storage(
        self,
        typ: HirType | None,
    ) -> bool: ...
    def _class_field_clean_callable_storage_abi(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> CallableStorageAbi | None: ...
    def _class_field_uses_clean_callable_storage(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> bool: ...
    def _class_field_clean_callable_tuple_abis(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _class_field_clean_callable_list_elem_abi(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> str | None: ...
    def _class_field_clean_callable_list_list_elem_abi(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> str | None: ...
    def _class_field_clean_callable_list_tuple_abis(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _class_field_clean_callable_dict_value_abi(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> str | None: ...
    def _class_field_clean_callable_dict_list_elem_abi(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> str | None: ...
    def _class_field_clean_callable_dict_tuple_abis(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _callable_storage_abi_for_clean_signature(
        self,
        typ: HirType | None,
    ) -> CallableStorageAbi | None: ...
    def _type_can_use_clean_callable_storage_context(
        self,
        typ: HirType | None,
    ) -> bool: ...
    def _tuple_type_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _tuple_type_list_elem_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _tuple_type_tuple_elem_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> NestedCallableAbis | None: ...
    def _tuple_type_dict_value_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _list_elem_tuple_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _list_elem_tuple_list_elem_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> NestedCallableAbis | None: ...
    def _list_elem_tuple_dict_value_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _list_elem_list_elem_callable_abi_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> str | None: ...
    def _dict_value_callable_abi_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> str | None: ...
    def _dict_value_list_elem_callable_abi_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> str | None: ...
    def _dict_value_tuple_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _dict_value_tuple_list_elem_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> NestedCallableAbis | None: ...
    def _dict_value_tuple_dict_value_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> OptionalCallableAbis | None: ...
    def _ref_inner_callable_storage_abi(
        self,
        ref_var: MirVar | None,
        ref_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _tuple_child_callable_storage_abi(
        self,
        tuple_callable_storage_abi: CallableStorageAbi | None,
        index: int,
    ) -> CallableStorageAbi | None: ...
    def _apply_list_element_callable_metadata(
        self,
        target: MirVar,
        elem_type: HirType | None,
        *,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: OptionalCallableAbis | None = None,
        elem_tuple_elem_list_elem_callable_abis: OptionalCallableAbis | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: NestedCallableAbis | None = None,
        elem_tuple_elem_dict_value_callable_abis: OptionalCallableAbis | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: OptionalCallableAbis | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: OptionalCallableAbis
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: NestedCallableAbis
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: OptionalCallableAbis
        | None = None,
        elem_ref_inner_callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...
    def _apply_dict_value_callable_metadata(
        self,
        target: MirVar,
        value_type: HirType | None,
        *,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: OptionalCallableAbis | None = None,
        value_tuple_elem_list_elem_callable_abis: OptionalCallableAbis | None = None,
        value_tuple_elem_tuple_elem_callable_abis: NestedCallableAbis | None = None,
        value_tuple_elem_dict_value_callable_abis: OptionalCallableAbis | None = None,
        value_ref_inner_callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...
    def _apply_projected_ref_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: CallableStorageMetadata,
    ) -> None: ...
    def _apply_projected_collection_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: CallableStorageMetadata,
    ) -> None: ...
    def _apply_projected_tuple_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: CallableStorageMetadata,
    ) -> None: ...
    def _apply_projected_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: Mapping[str, object],
    ) -> None: ...
    def _expr_lowers_to_clean_callable(
        self,
        expr: HirExpression | None,
    ) -> bool: ...
    def _mark_ref_inner_clean_callable_storage_abi(
        self,
        result: MirVar,
        ref_type: HirType | None,
    ) -> None: ...
