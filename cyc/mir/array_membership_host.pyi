"""Declare host capabilities required by array membership lowering."""

from typing import Protocol

from cyc.hir.nodes import HirArrayType, HirExpression, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirBasicBlock, MirFunction, MirVar

__all__: list[str] = ["ArrayMembershipLoweringHost"]

class ArrayMembershipLoweringHost(Protocol):
    """Declare array element-address, expression, and callable metadata capabilities."""

    @property
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...
    _current_func: MirFunction

    def _apply_array_element_callable_storage_metadata(
        self,
        target: MirVar,
        element_type: HirType,
        array_var: MirVar,
        array_callable_storage_abi: CallableStorageAbi | None,
    ) -> None: ...
    def _array_size(self, array_type: HirArrayType) -> int: ...
    def _lower_expr(self, expr: HirExpression) -> tuple[MirVar, HirType | None]: ...
    def _lower_lvalue_addr(self, expression: HirExpression) -> MirVar: ...
    def _const_array_membership_bool(self, value: bool) -> MirVar: ...
    def _lower_array_membership_elem(
        self,
        array_ptr: MirVar,
        array_type: HirArrayType,
        index: int,
        array_callable_storage_abi: CallableStorageAbi | None,
    ) -> MirVar: ...
    def _or_array_membership_bool(
        self, left: MirVar, right: MirVar
    ) -> MirVar: ...
