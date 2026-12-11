"""Declare capabilities consumed by lvalue lowering from the full MIR lowerer."""

from typing import Protocol

from cyc.hir.nodes import (
    HirExpression,
    HirFunction,
    HirSubscript,
    HirTupleType,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_host import ExpressionLoweringContext
from cyc.mir.ir import MirVar

__all__: list[str] = ["LvalueLoweringHost"]

class LvalueLoweringHost(ExpressionLoweringContext, Protocol):
    """Declare host state and collaboration capabilities of lvalue lowering for static checking."""

    def _owned_cleanup_may_unwind(self, typ: HirType) -> bool: ...
    def _owned_cleanup_has_user_destructor(self, typ: HirType) -> bool: ...
    def _active_zero_cost_call_unwind_label(self) -> str | None: ...
    def _emit_sequence_protocol_getitem_addr(
        self,
        object_variable: MirVar,
        index_variable: MirVar,
        getitem_method: HirFunction,
    ) -> MirVar | None: ...
    def _lower_dynamic_tuple_subscript_addr(
        self,
        expression: HirSubscript,
        tuple_type: HirTupleType,
    ) -> MirVar: ...
    def _tuple_elem_addr(
        self,
        tuple_ptr: MirVar,
        element_type: HirType,
        index: int,
        name: str,
    ) -> MirVar: ...
    def _apply_array_element_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        array_variable: MirVar | None,
        array_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _list_element_callable_storage_abi(
        self,
        list_variable: MirVar | None,
        list_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _dict_value_callable_storage_abi(
        self,
        dict_variable: MirVar | None,
        dict_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _project_dict_value_callable_metadata(
        self,
        dict_variable: MirVar | None,
        dict_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> dict[str, object]: ...
    def _apply_list_element_callable_metadata(
        self,
        target: MirVar,
        element_type: HirType | None,
        **metadata: object,
    ) -> None: ...
    def _apply_dict_value_callable_metadata(
        self,
        target: MirVar,
        value_type: HirType | None,
        **metadata: object,
    ) -> None: ...
    def _lower_slice_index_parts(
        self, expression: HirExpression
    ) -> dict[str, MirVar | bool]: ...
    def _lower_slice_field(
        self, expression: HirExpression, field_name: str
    ) -> MirVar: ...
    def _lower_slice_bool_field(
        self, expression: HirExpression, field_name: str
    ) -> MirVar: ...
