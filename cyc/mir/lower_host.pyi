"""声明 MIR lower composition fragments 消费的静态宿主能力。"""

from collections.abc import Mapping
from typing import Protocol, overload

from cyc.hir.nodes import (
    HirAssign,
    HirDel,
    HirExpression,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirType,
    HirVarDecl,
    HirWhile,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_models import CleanupEntry
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.ir import MirBasicBlock, MirFunction, MirVar
from cyc.mir.lower_contract import FinallyBody, FinallyFrame

__all__: list[str] = ["LoweringHost"]

class LoweringHost(Protocol):
    """声明 composition fragments 从完整 MIR lowerer 消费的能力。"""

    _current_func: MirFunction
    @property
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...
    @property
    def _for_depth(self) -> int: ...
    @_for_depth.setter
    def _for_depth(self, value: int) -> None: ...
    _finally_stack: list[FinallyFrame]
    _cleanup_vars: list[CleanupEntry]
    _var_map: dict[str, MirVar]

    def _lower_stmt(self, _statement: HirStatement) -> None: ...
    def _lower_var_decl(self, decl: HirVarDecl) -> None: ...
    def _lower_assign(self, _statement: HirAssign) -> None: ...
    def _lower_if(self, _statement: HirIf) -> None: ...
    def _lower_match(self, _statement: HirMatch) -> None: ...
    def _lower_while(self, _statement: HirWhile) -> None: ...
    def _lower_for(self, _statement: HirFor) -> None: ...
    def _lower_try(self, _statement: HirTry) -> None: ...
    def _lower_raise(self, _statement: HirRaise) -> None: ...
    def _lower_del(self, _statement: HirDel) -> None: ...
    def _lower_nested_function(self, _function: HirFunction) -> None: ...
    def _lower_break(self) -> None: ...
    def _lower_continue(self) -> None: ...
    def _lower_return(self, _statement: HirReturn) -> None: ...
    def _is_stop_iteration_raise(self, _statement: HirRaise) -> bool: ...
    def _lower_expr(self, expression: HirExpression) -> ExpressionLoweringResult: ...
    def _enter_scope(self) -> None: ...
    def _leave_scope(self) -> None: ...
    def _emit_active_finally_bodies(
        self,
        *,
        target_check_label: str | None = None,
    ) -> None: ...
    def _emit_finally_body(
        self,
        _frame_or_body: FinallyFrame | FinallyBody,
    ) -> None: ...
    def _emit_finally_override_exception_cleanup(self) -> None: ...
    def _emit_zero_cost_finally_override_exception_cleanup(self) -> None: ...
    def _emit_active_zero_cost_end_catch(self) -> None: ...
    def _emit_active_caught_exception_payload_cleanup(self) -> None: ...
    def _emit_function_exit_cleanups(self) -> None: ...
    def _emit_dynamic_cleanup_deactivate_for_alloc(self, alloc: MirVar) -> None: ...
    def _emit_return_exit_cleanups(
        self,
        *,
        moved_class_temp: MirVar | None = None,
    ) -> bool: ...
    @overload
    def _canonical_type(self, _value_type: None) -> None: ...
    @overload
    def _canonical_type(self, _value_type: HirType) -> HirType: ...
    def _canonical_type(self, _value_type: HirType | None) -> HirType | None: ...
    def _is_none_type(self, _value_type: HirType | None) -> bool: ...
    def _prepare_return_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar: ...
    def _materialize_direct_return_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar | None: ...
    def _prepare_array_return_value(
        self,
        _value: MirVar,
        _function: MirFunction,
    ) -> MirVar: ...
    def _prepare_callable_return_value(
        self,
        _value: MirVar,
        _function: MirFunction,
    ) -> MirVar: ...
    def _prepare_list_return_value(
        self,
        _value: MirVar,
        _function: MirFunction,
    ) -> MirVar: ...
    def _prepare_dict_return_value(
        self,
        _value: MirVar,
        _function: MirFunction,
    ) -> MirVar: ...
    def _prepare_set_return_value(
        self,
        _value: MirVar,
        _function: MirFunction,
    ) -> MirVar: ...
    def _prepare_tuple_return_value(
        self,
        _value: MirVar,
        _function: MirFunction,
    ) -> MirVar: ...
    def _prepare_variant_return_value(
        self,
        _value: MirVar,
        _function: MirFunction,
    ) -> MirVar: ...
    def _class_name_from_type(self, typ: HirType | None) -> str | None: ...
    def _class_has_cleanup_effect(
        self, class_name: str | None
    ) -> bool: ...
    def _class_fields_have_cleanup_effect(
        self, class_name: str, visiting: set[str] | None = None
    ) -> bool: ...
    def _register_owned_iterator(
        self, name: str, value_type: HirType | None
    ) -> None: ...
    def _emit_destructor_for_address(
        self, addr: MirVar, typ: HirType | None
    ) -> None: ...
    def _copy_callable_storage_abi(
        self,
        _target: MirVar,
        _source: MirVar | None,
    ) -> None: ...
    def _copy_callable_storage_abi_preserving_existing(
        self,
        _target: MirVar,
        _source: MirVar | None,
    ) -> None: ...
    def _project_list_element_callable_metadata(
        self,
        _value: MirVar | None,
        _storage_abi: CallableStorageAbi | None = None,
    ) -> dict[str, object]: ...
    def _project_dict_value_callable_metadata(
        self,
        _value: MirVar | None,
        _storage_abi: CallableStorageAbi | None = None,
    ) -> dict[str, object]: ...
    def _project_set_element_callable_metadata(
        self,
        _value: MirVar | None,
        _storage_abi: CallableStorageAbi | None = None,
    ) -> dict[str, object]: ...
    def _apply_projected_callable_storage_metadata(
        self,
        _target: MirVar,
        _target_type: HirType | None,
        _metadata: Mapping[str, object],
    ) -> None: ...
