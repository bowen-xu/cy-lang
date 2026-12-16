"""Declare static host capabilities consumed by variant lowering fragments."""

from collections.abc import Mapping, Sequence
from typing import Protocol

from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirParam,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.ir import MirBasicBlock, MirFunction, MirOperand, MirVar
from cyc.mir.variant_contract import (
    ConstructorDefaultArgumentKey,
    ConstructorTableArguments,
    TypeObjectConstructorCase,
    TypeObjectStaticCase,
    VariantLoweringResult,
    VariantMethodCase,
)

__all__: list[str] = ["VariantLoweringHost"]

class VariantLoweringHost(Protocol):
    """Declare capabilities consumed by variant fragments from the full MIR lowerer."""

    _current_func: MirFunction
    @property
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...
    @property
    def _cleanup_vars(self) -> list[CleanupEntry]: ...
    @_cleanup_vars.setter
    def _cleanup_vars(self, value: list[CleanupEntry]) -> None: ...
    _classes: Mapping[str, HirClass]
    _class_fields: Mapping[str, object]
    _module_name: str | None
    @property
    def _externalize_imported_dependencies(self) -> bool: ...
    @_externalize_imported_dependencies.setter
    def _externalize_imported_dependencies(self, value: bool) -> None: ...

    def _canonical_type(self, value_type: HirType | None) -> HirType | None: ...
    def _lower_expr(self, expression: HirExpression) -> VariantLoweringResult: ...
    def _lower_expr_with_callable_abi_context(
        self,
        expr: HirExpression,
        *,
        expected_type: HirType | None,
        allow_clean_callable: bool,
    ) -> VariantLoweringResult: ...
    def _is_lowerable_lvalue_expr(self, expression: HirExpression) -> bool: ...
    def _lower_lvalue_addr(self, expression: HirExpression) -> MirVar: ...
    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]: ...
    def _lower_attr_call_args_with_callable_abi(
        self,
        args: list[HirExpression],
        resolved_function: HirFunction | None,
        *,
        param_offset: int = 0,
        allow_clean_callable_arg: bool | None = None,
        clean_callable_param_indices: set[int] | None = None,
        load_class_value_args: bool = False,
        call_expr: HirCall | None = None,
    ) -> list[MirVar]: ...
    def _materialize_owned_call_args(
        self,
        lowered_args: list[MirVar],
        arg_expressions: list[HirExpression],
        params: Sequence[HirParam | HirType | None],
        *,
        param_offset: int = 0,
        clean_callable_params: bool = True,
        clean_callable_param_indices: set[int] | None = None,
    ) -> list[MirVar]: ...
    def _emit_call_or_invoke(
        self,
        *,
        callee: MirOperand,
        args: list[MirVar],
        dest: MirVar,
        return_type: HirType | None,
        unwind_label: str | None = None,
        may_unwind_for_cleanup: bool = False,
    ) -> MirBasicBlock | None: ...
    def _call_may_unwind_for_function_cleanup(
        self,
        function: HirFunction | None,
    ) -> bool: ...
    def _function_exception_effect_summary(
        self,
        function: HirFunction,
        visiting: set[int] | None = None,
    ) -> ExceptionEffectSummary: ...
    def _function_supports_zero_cost_fast_path(
        self,
        function: HirFunction,
    ) -> bool: ...
    def _call_site_uses_clean_value_param_abi(
        self,
        function: HirFunction | None,
    ) -> bool: ...
    def _current_function_can_use_clean_dynamic_dispatch(self) -> bool: ...
    def _current_function_uses_zero_cost_call_cleanup(self) -> bool: ...
    def _uses_zero_cost_exceptions(self) -> bool: ...
    def _active_zero_cost_call_unwind_label(self) -> str | None: ...
    def _zero_cost_function_needs_cleanup(self) -> bool: ...
    def _zero_cost_function_cleanup_unwind_label(
        self,
        *,
        force: bool = False,
    ) -> str: ...
    def _type_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _type_contains_runtime_callable_storage(
        self,
        value_type: HirType | None,
    ) -> bool: ...
    def _expr_lowers_to_clean_callable(self, expression: HirExpression) -> bool: ...
    def _callable_storage_abi_for_clean_signature(
        self,
        value_type: HirType | None,
    ) -> CallableStorageAbi | None: ...
    def _runtime_type_id(self, value_type: HirType | None) -> int: ...
    def _lower_constructor_arg_exprs(
        self,
        constructor: HirFunction | None,
        call: HirCall,
    ) -> list[MirVar]: ...
    def _emit_constructor_call(
        self,
        *,
        class_name: str,
        self_var: MirVar,
        ctor: HirFunction | None,
        args: list[MirVar],
        unwind_label: str | None = None,
    ) -> None: ...
    def _discard_class_cleanup_for_var(self, variable: MirVar) -> None: ...
    def _register_owned_type_object_result(
        self,
        name: str,
        value_type: HirType | None,
    ) -> None: ...
    def _emit_cleanup_range(self, start: int, end: int) -> None: ...
    def _register_type_object_static_witness_table(
        self,
        *,
        target_name: str,
        method_name: str,
        cases: Sequence[TypeObjectStaticCase],
    ) -> str: ...
    def _register_type_object_constructor_table(
        self,
        *,
        target_name: str,
        cases: Sequence[TypeObjectConstructorCase],
    ) -> str: ...
    def _enable_type_object_constructor_table_helpers(
        self,
        *,
        table_symbol: str,
        cases: Sequence[TypeObjectConstructorCase],
        arg_types: tuple[HirType | None, ...],
        arg_callable_abis: tuple[str | None, ...] = (),
        arg_callable_storage_abis: tuple[CallableStorageAbi | None, ...] = (),
    ) -> None: ...
    def _mark_callable_result_storage_abi_from_functions(
        self,
        result: MirVar,
        result_type: HirType | None,
        functions: list[HirFunction],
    ) -> None: ...
    def _param_declared_type(self, param: HirParam) -> HirType | None: ...
    def _can_emit_interface_type_object_constructor_table_call(
        self,
        expr: HirCall,
        cases: Sequence[TypeObjectConstructorCase],
        table_symbol: str | None,
        *,
        owned_result: bool | None = None,
    ) -> bool: ...
    def _interface_type_object_constructor_default_arg_key(
        self,
        expression: HirExpression,
    ) -> ConstructorDefaultArgumentKey | None: ...
    def _type_object_param_type_can_use_clean_callable_storage_abi(
        self,
        value_type: HirType | None,
    ) -> bool: ...
    def _type_object_constructor_call_needs_owned_arg_cleanup(self) -> bool: ...
    def _interface_type_object_constructor_table_args(
        self,
        expr: HirCall,
        cases: Sequence[TypeObjectConstructorCase],
    ) -> ConstructorTableArguments | None: ...
    def _interface_type_object_constructor_clean_callable_arg_indices(
        self,
        cases: Sequence[TypeObjectConstructorCase],
        expected_arg_types: Sequence[HirType | None],
    ) -> set[int] | None: ...
    def _type_object_clean_callable_storage_abis_for_args(
        self,
        arg_types: Sequence[HirType | None],
        clean_indices: set[int],
    ) -> tuple[CallableStorageAbi | None, ...]: ...
    def _interface_type_object_constructor_cases_may_unwind(
        self,
        cases: Sequence[TypeObjectConstructorCase],
    ) -> bool: ...
    def _interface_type_object_constructor_uses_owned_result(
        self,
        expr: HirCall,
        result_type: HirType | None,
    ) -> bool: ...
    def _emit_interface_type_object_constructor_table_call(
        self,
        expr: HirCall,
        type_object_value: MirVar,
        cases: Sequence[TypeObjectConstructorCase],
        table_symbol: str | None,
        result_type: HirType | None,
        *,
        result_address: MirVar | None = None,
    ) -> VariantLoweringResult: ...
    def _emit_interface_type_object_constructor_dispatch(
        self,
        type_object_value: MirVar,
        cases: Sequence[TypeObjectConstructorCase],
        case_blocks: Sequence[MirBasicBlock],
        trap_block: MirBasicBlock,
        table_symbol: str | None = None,
    ) -> None: ...
    def _materialize_owned_variant_call_args(
        self,
        lowered_args: list[MirVar],
        arg_expressions: list[HirExpression],
        method: HirFunction | None,
        *,
        param_offset: int = 0,
    ) -> list[MirVar]: ...
    def _emit_variant_member_staticmethod_call(
        self,
        expr: HirCall,
        method: HirFunction,
        result_type: HirType | None,
    ) -> MirVar: ...
    def _emit_variant_member_method_call(
        self,
        expr: HirCall,
        receiver: MirVar,
        method: HirFunction,
        result_type: HirType | None,
        member_type: HirType | None = None,
    ) -> MirVar: ...
    def _emit_variant_method_dispatch(
        self,
        tag_var: MirVar,
        cases: Sequence[VariantMethodCase],
        case_blocks: Sequence[MirBasicBlock],
        trap_block: MirBasicBlock,
    ) -> None: ...
    def _emit_variant_method_receiver(
        self,
        expr: HirCall,
        variant_addr: MirVar | None,
        variant_value: MirVar,
        member_index: int,
        member_type: HirType,
    ) -> MirVar: ...
    def _variant_method_object_addr(
        self,
        expression: HirExpression,
    ) -> MirVar | None: ...
    def _variant_method_needs_member_addr(
        self,
        cases: Sequence[VariantMethodCase],
    ) -> bool: ...
    def _mark_dispatch_call_result_abi(
        self,
        result: MirVar,
        result_type: HirType | None,
        methods: list[HirFunction],
    ) -> None: ...
    def _discard_variant_case_cleanup(self, start: int) -> None: ...
    def _emit_and_discard_variant_case_cleanup(self, start: int) -> None: ...
    def _is_none_type(self, value_type: HirType | None) -> bool: ...
    def _is_class_value_variant_member(self, member_type: HirType) -> bool: ...
    def _variant_method_receiver_class(
        self,
        member_type: HirType | None,
    ) -> str | None: ...
    def _can_emit_type_object_static_table_call(
        self,
        expr: HirCall,
        cases: Sequence[TypeObjectStaticCase],
        table_symbol: str | None,
    ) -> bool: ...
    def _type_object_static_clean_callable_param_indices(
        self,
        requirement: HirFunction,
        cases: Sequence[TypeObjectStaticCase],
    ) -> set[int] | None: ...
    def _type_object_static_cases_may_unwind(
        self,
        cases: Sequence[TypeObjectStaticCase],
    ) -> bool: ...
    def _type_object_static_method_has_exact_slot_abi(
        self,
        method: HirFunction,
        requirement: HirFunction,
    ) -> bool: ...
    def _type_object_static_call_args_may_need_owned_cleanup(
        self,
        requirement: HirFunction | None,
    ) -> bool: ...
    def _materialize_owned_type_object_static_args(
        self,
        lowered_args: list[MirVar],
        arg_expressions: list[HirExpression],
        requirement: HirFunction | None,
        *,
        clean_callable_param_indices: set[int] | None = None,
    ) -> list[MirVar]: ...
    def _emit_type_object_static_table_call(
        self,
        expr: HirCall,
        type_object_value: MirVar,
        cases: Sequence[TypeObjectStaticCase],
        table_symbol: str | None,
        result_type: HirType | None,
    ) -> VariantLoweringResult: ...
    def _emit_type_object_static_dispatch(
        self,
        type_object_value: MirVar,
        cases: Sequence[TypeObjectStaticCase],
        case_blocks: Sequence[MirBasicBlock],
        trap_block: MirBasicBlock,
        table_symbol: str | None = None,
    ) -> None: ...
    def _type_object_constructor_args_may_need_owned_cleanup(
        self,
        arg_types: Sequence[HirType | None],
    ) -> bool: ...
    def _emit_variant_type_object_constructor_dispatch(
        self,
        tag_var: MirVar,
        cases: Sequence[TypeObjectConstructorCase],
        case_blocks: Sequence[MirBasicBlock],
        trap_block: MirBasicBlock,
    ) -> None: ...
