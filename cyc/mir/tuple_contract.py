"""Static host contract shared by tuple lowering fragments."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, overload

from cyc.hir.nodes import HirBinOp, HirExpression, HirSubscript, HirTupleType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.expression_helper_contract import CallableStorageMetadata
from cyc.mir.ir import MirBasicBlock, MirFunction, MirVar, Opcode

__all__: list[str] = ["TupleLoweringHost"]


class TupleLoweringHost(Protocol):
    """Declare narrow capabilities required for tuple comparison/subscript lowering."""

    @property
    def _current_func(self) -> MirFunction: ...

    @property
    def _current_block(self) -> MirBasicBlock: ...

    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...

    @overload
    def _canonical_type(self, typ: None) -> None: ...

    @overload
    def _canonical_type(self, typ: HirType) -> HirType: ...

    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...

    def _lower_expr(self, expression: HirExpression) -> ExpressionLoweringResult: ...

    def _copy_callable_storage_abi(self, target: MirVar, source: MirVar) -> None: ...

    def _is_lowerable_lvalue_expr(self, expr: HirExpression) -> bool: ...

    def _lower_lvalue_addr(self, expression: HirExpression) -> MirVar: ...

    def _match_narrowed_expr_var(self, expr: HirExpression) -> MirVar | None: ...

    def _types_match(self, left: HirType, right: HirType) -> bool: ...

    def _callable_storage_has_child_coverage(
        self, abi: CallableStorageAbi, kind: str, count: int
    ) -> bool: ...

    def _tuple_child_callable_storage_abi(
        self, abi: CallableStorageAbi, index: int
    ) -> CallableStorageAbi | None: ...

    def _coerce_tuple_iter_value(
        self, value: MirVar, value_type: HirType, target_type: HirType | None
    ) -> MirVar: ...

    def _project_tuple_element_callable_metadata(
        self,
        tuple_ptr: MirVar,
        index: int,
        tuple_callable_storage_abi: CallableStorageAbi | None,
    ) -> CallableStorageMetadata: ...

    def _apply_projected_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: Mapping[str, object],
    ) -> None: ...

    def _and_bool_vars(self, left: MirVar, right: MirVar, name: str) -> MirVar: ...

    def _or_bool_vars(self, left: MirVar, right: MirVar, name: str) -> MirVar: ...

    def _not_bool_var(
        self, value: MirVar, result_type: HirType | None, name: str
    ) -> MirVar: ...

    def _const_bool_var(self, value: bool, name: str) -> MirVar: ...

    def _tuple_elem_addr(
        self, tuple_ptr: MirVar, elem_type: HirType, index: int, name: str
    ) -> MirVar: ...

    def _homogeneous_tuple_lvalue_type(
        self, tuple_type: HirTupleType
    ) -> HirType | None: ...

    def _lower_static_tuple_subscript_value(
        self, expr: HirSubscript, tuple_type: HirTupleType, index: int
    ) -> tuple[MirVar, HirType | None]: ...

    def _lower_dynamic_tuple_subscript_value(
        self, expr: HirSubscript, tuple_type: HirTupleType
    ) -> tuple[MirVar, HirType | None]: ...

    def _tuple_subscript_source_addr(self, expr: HirSubscript) -> MirVar: ...

    def _dynamic_tuple_subscript_callable_storage_abi(
        self, tuple_ptr: MirVar, tuple_type: HirTupleType, result_type: HirType
    ) -> CallableStorageAbi | None: ...

    def _project_dynamic_tuple_subscript_metadata(
        self, callable_storage_abi: CallableStorageAbi | None
    ) -> CallableStorageMetadata: ...

    def _emit_tuple_index_dispatch(
        self, index_var: MirVar, cases: list[MirBasicBlock], trap_block: MirBasicBlock
    ) -> None: ...

    def _lower_empty_tuple_comparison(
        self, expr: HirBinOp
    ) -> tuple[MirVar, HirType | None]: ...

    def _lower_tuple_comparison_expr(
        self, expr: HirBinOp
    ) -> tuple[MirVar, HirType | None]: ...

    def _lower_tuple_operand_addr(self, expr: HirExpression) -> MirVar: ...

    def _lower_tuple_all_equal(
        self,
        left_ptr: MirVar,
        right_ptr: MirVar,
        left_type: HirTupleType,
        right_type: HirTupleType,
    ) -> MirVar: ...

    def _lower_tuple_less_than(
        self,
        left_ptr: MirVar,
        right_ptr: MirVar,
        left_type: HirTupleType,
        right_type: HirTupleType,
    ) -> MirVar: ...

    def _lower_tuple_elem_comparison(
        self,
        left_ptr: MirVar,
        right_ptr: MirVar,
        left_elem_type: HirType,
        right_elem_type: HirType,
        index: int,
        opcode: Opcode,
        name: str,
    ) -> MirVar: ...

    def _load_tuple_equality_elem(
        self, addr: MirVar, typ: HirType, name: str
    ) -> MirVar: ...
