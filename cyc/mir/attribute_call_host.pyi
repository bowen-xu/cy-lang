"""Declare static host capabilities consumed by attribute-call fragments."""

from collections.abc import Sequence
from typing import Literal, Protocol, overload

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirDictType,
    HirExpression,
    HirFunction,
    HirListType,
    HirParam,
    HirSetType,
    HirSubscript,
    HirType,
)
from cyc.mir.attribute_call_contract import AttributeCallResult
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_helper_contract import CallableStorageMetadata
from cyc.mir.ir import MirBasicBlock, MirFunction, MirOperand, MirVar, Opcode

__all__: list[str] = ["AttributeCallLoweringContext"]

class AttributeCallLoweringContext(Protocol):
    """Declare capabilities consumed by attribute-call fragments from the host lowerer."""

    @property
    def _current_func(self) -> MirFunction: ...
    @_current_func.setter
    def _current_func(self, value: MirFunction) -> None: ...
    @property
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...
    @property
    def _classes(self) -> dict[str, HirClass]: ...
    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None: ...
    @property
    def _class_fields(self) -> dict[str, dict[str, int]]: ...
    @_class_fields.setter
    def _class_fields(self, value: dict[str, dict[str, int]]) -> None: ...
    @property
    def _class_methods(self) -> dict[str, set[str]]: ...
    @_class_methods.setter
    def _class_methods(self, value: dict[str, set[str]]) -> None: ...

    @overload
    def _canonical_type(self, typ: None) -> None: ...
    @overload
    def _canonical_type(self, typ: HirType) -> HirType: ...
    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _lower_expr(self, expression: HirExpression) -> AttributeCallResult: ...
    def _lower_expr_with_callable_abi_context(
        self,
        expr: HirExpression,
        *,
        expected_type: HirType | None,
        allow_clean_callable: bool,
    ) -> AttributeCallResult: ...
    def _lower_lvalue_addr(self, expression: HirExpression) -> MirVar: ...
    def _lower_subscript_addr(self, _expr: HirSubscript) -> MirVar | None: ...
    def _is_lowerable_lvalue_expr(self, expression: HirExpression) -> bool: ...
    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]: ...
    def _materialize_owned_call_args(
        self,
        lowered_args: list[MirVar],
        arg_exprs: Sequence[HirExpression | MirVar],
        params: Sequence[HirParam | HirType],
        *,
        param_offset: int = 0,
        clean_callable_params: bool = True,
        clean_callable_param_indices: set[int] | None = None,
    ) -> list[MirVar]: ...
    def _call_site_uses_clean_value_param_abi(
        self,
        func: HirFunction | None,
    ) -> bool: ...
    def _current_function_uses_zero_cost_call_cleanup(self) -> bool: ...
    def _current_function_can_use_clean_dynamic_dispatch(self) -> bool: ...
    def _type_can_use_clean_callable_storage_context(
        self,
        typ: HirType | None,
    ) -> bool: ...
    def _project_list_element_callable_metadata(
        self,
        list_var: MirVar | None,
        list_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageMetadata: ...
    def _project_set_element_callable_metadata(
        self,
        set_var: MirVar | None,
        set_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageMetadata: ...
    def _mark_callable_result_storage_abi(
        self,
        result: MirVar,
        result_type: HirType | None,
        *,
        returns_clean_callable: bool = False,
        returns_clean_list: bool = False,
        returns_clean_dict: bool = False,
        returns_clean_set: bool = False,
        returns_clean_tuple: bool = False,
        returns_clean_array: bool = False,
    ) -> None: ...
    def _mark_callable_result_storage_abi_from_function(
        self,
        result: MirVar,
        result_type: HirType | None,
        func: HirFunction | None,
    ) -> None: ...
    def _mark_ref_inner_clean_callable_storage_abi(
        self,
        result: MirVar,
        ref_type: HirType | None,
    ) -> None: ...
    def _class_hint_for_expr(self, expr: HirExpression) -> str | None: ...
    def _function_abi_symbol_name(
        self,
        func: HirFunction,
        *,
        fallback_owner_name: str | None = None,
    ) -> str: ...
    def _lowered_function_name(self, func: HirFunction) -> str: ...
    def _emit_call_or_invoke(
        self,
        *,
        callee: MirOperand,
        args: list[MirVar],
        dest: MirVar,
        return_type: HirType | None,
        unwind_label: str | None = None,
        may_unwind_for_cleanup: bool = False,
    ) -> bool: ...
    def _emit_zero_cost_invoke_call(
        self,
        *,
        callee: MirOperand,
        args: list[MirVar],
        dest: MirVar,
        return_type: HirType | None,
        unwind_label: str,
        normal_label_prefix: str = "invoke_normal",
    ) -> MirBasicBlock: ...
    def _call_may_unwind_for_function_cleanup(
        self,
        function: HirFunction | None,
    ) -> bool: ...
    def _active_zero_cost_call_unwind_label(self) -> str | None: ...
    def _active_zero_cost_unwind_label(self) -> str | None: ...
    def _active_zero_cost_catch_cleanup_label(self) -> str | None: ...
    def _zero_cost_function_cleanup_unwind_label(
        self,
        *,
        force: bool = False,
    ) -> str | None: ...
    def _zero_cost_function_needs_cleanup(self) -> bool: ...
    def _vref_dynamic_call_can_use_clean_abi(self, call: HirCall) -> bool: ...
    def _clean_vref_call_unwind_label(self) -> str | None: ...
    def _emit_clean_vref_invoke(
        self,
        *,
        obj_var: MirVar,
        method: HirFunction,
        target_type: HirType,
        lowered_args: list[MirVar],
        result: MirVar,
        return_type: HirType | None,
        unwind_label: str,
    ) -> None: ...
    def _clean_vref_call_may_unwind_for_function_cleanup(
        self,
        clean_vref_call: bool,
    ) -> bool: ...
    def _lower_string_method_call(
        self,
        expr: HirCall,
        obj_var: MirVar,
        method_name: str,
    ) -> AttributeCallResult | None: ...
    def _emit_string_unary_method(
        self,
        expr: HirCall,
        obj_var: MirVar,
        argument_var: MirVar,
        opcode: Opcode,
        variable_name: str,
    ) -> AttributeCallResult: ...
    def _vref_method_param_uses_clean_callable_abi(
        self,
        method: HirFunction,
        param_index: int,
    ) -> bool: ...
    def _primitive_method_target(
        self,
        obj_type: HirType | None,
        method_name: str,
    ) -> str | None | Literal[False]: ...
    def _lower_dict_view_expr(
        self,
        expr: HirCall,
    ) -> AttributeCallResult | None: ...
    def _lower_builtin_contains_method_call(
        self,
        expr: HirCall,
    ) -> AttributeCallResult | None: ...
    def _lower_type_object_static_method_call(
        self,
        expr: HirCall,
    ) -> AttributeCallResult: ...
    def _lower_variant_method_call(
        self,
        expr: HirCall,
    ) -> AttributeCallResult: ...
    def _lower_vref_method_call(
        self,
        expr: HirCall,
        obj: HirExpression,
        method_name: str,
    ) -> AttributeCallResult: ...
    def _lower_primitive_method_call(
        self,
        expr: HirCall,
        obj: HirExpression,
        method_name: str,
    ) -> AttributeCallResult | None: ...
    def _lower_collection_method_call(
        self,
        expr: HirCall,
        obj: HirExpression,
        method_name: str,
    ) -> AttributeCallResult | None: ...
    def _lower_class_method_call(
        self,
        expr: HirCall,
        obj: HirExpression,
        method_name: str,
    ) -> AttributeCallResult: ...
    def _lower_class_staticmethod_call(
        self,
        expr: HirCall,
    ) -> AttributeCallResult: ...
    def _lower_list_append(
        self, expr: HirCall, obj: HirExpression, list_type: HirListType
    ) -> AttributeCallResult: ...
    def _lower_set_add(
        self, expr: HirCall, obj: HirExpression, set_type: HirSetType
    ) -> AttributeCallResult: ...
    def _lower_dict_remove(
        self, expr: HirCall, obj: HirExpression, dict_type: HirDictType
    ) -> AttributeCallResult: ...
    def _lower_set_remove(
        self, expr: HirCall, obj: HirExpression, set_type: HirSetType
    ) -> AttributeCallResult: ...
    def _emit_collection_remove(
        self,
        expr: HirCall,
        obj_var: MirVar,
        opcode: Opcode,
        metadata: dict[str, object],
    ) -> AttributeCallResult: ...
    def _owner_class_name_for_resolved_method(
        self, receiver_cls_name: str, method: HirFunction | None
    ) -> str | None: ...
    @staticmethod
    def _non_variadic_params(method: HirFunction) -> list[HirType | None]: ...
    def _parameter_types_match(
        self, left: list[HirType | None], right: list[HirType | None]
    ) -> bool: ...
    def _lower_attr_call_args_with_callable_abi(
        self,
        args: list[HirExpression],
        resolved_func: HirFunction | None,
        *,
        param_offset: int = 0,
        allow_clean_callable_arg: bool | None = None,
        clean_callable_param_indices: set[int] | None = None,
        load_class_value_args: bool = False,
        call_expr: HirCall | None = None,
    ) -> list[MirVar]: ...
    def _materialize_owned_attr_call_args(
        self,
        lowered_args: list[MirVar],
        arg_exprs: list[HirExpression],
        resolved_func: HirFunction | None,
        *,
        param_offset: int = 0,
        clean_callable_param_indices: set[int] | None = None,
    ) -> list[MirVar]: ...
    def _attr_call_needs_owned_arg_cleanup(self) -> bool: ...
    def _load_closed_class_value_arg(
        self,
        argument_var: MirVar,
        expected_type: HirType | None,
    ) -> MirVar: ...
    def _mark_attr_call_callable_return_abi(
        self,
        result: MirVar,
        resolved_func: HirFunction | None,
    ) -> None: ...
    def _method_binds_receiver(self, method: HirFunction | None) -> bool: ...
    def _adjust_method_receiver_to_owner(
        self,
        obj_var: MirVar,
        cls_name: str,
        owner_cls_name: str,
    ) -> MirVar: ...
