"""声明 match control-flow lowering 消费的宿主能力。"""

from cyc.hir.nodes import (
    HirExpression,
    HirIsinstance,
    HirStatement,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.ir import MirBasicBlock, MirFunction, MirVar

__all__: list[str] = ["MatchControlFlowHost"]

class MatchControlFlowHost:
    """声明完整 MIR lowerer 向 match control flow 提供的能力。"""

    @property
    def _current_func(self) -> MirFunction: ...
    @_current_func.setter
    def _current_func(self, value: MirFunction) -> None: ...
    _current_block: MirBasicBlock
    _var_map: dict[str, MirVar]
    @property
    def _match_narrowing_stack(self) -> list[dict[str, MirVar | None]]: ...
    @_match_narrowing_stack.setter
    def _match_narrowing_stack(
        self, value: list[dict[str, MirVar | None]]
    ) -> None: ...

    def _preallocate_type_object_union_locals(
        self, _statement: HirStatement
    ) -> None: ...
    def _enter_scope(self) -> None: ...
    def _leave_scope(self) -> None: ...
    def _lower_stmt(self, _statement: HirStatement) -> None: ...
    def _lower_expr(self, expr: HirExpression) -> ExpressionLoweringResult: ...
    def _lower_isinstance_expr(
        self,
        expr: HirIsinstance,
    ) -> ExpressionLoweringResult: ...
    def _is_lowerable_lvalue_expr(self, expr: HirExpression) -> bool: ...
    def _lower_lvalue_addr(
        self, expr: HirExpression, *, use_narrowing: bool = True
    ) -> MirVar: ...
    def _mark_clean_callable_storage_abi(
        self,
        result: MirVar,
        typ: HirType | None,
    ) -> None: ...
    def _is_class_value_variant_member(self, member_type: HirType) -> bool: ...
    def _variant_method_receiver_class(
        self,
        member_type: HirType | None,
    ) -> str | None: ...
    def _callable_storage_abi_for_clean_signature(
        self,
        typ: HirType | None,
    ) -> CallableStorageAbi | None: ...
