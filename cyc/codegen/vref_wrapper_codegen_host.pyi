"""Declare static host capabilities consumed by the vref wrapper codegen responsibility module."""

from collections.abc import Iterable, Sequence
from typing import Protocol

from cyc.codegen.vref_wrapper_codegen_contracts import (
    VrefInterfaceSlotKey,
    VrefIRFunctionLike,
    VrefIRValueLike,
)
from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirParam,
    HirProtocol,
    HirTupleType,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.module_abi import MirCallableAbiMetadata

__all__: list[str] = ["VrefWrapperCodegenHost"]

class VrefWrapperCodegenHost(Protocol):
    """Declare capabilities consumed by vref wrapper fragments from composite codegen."""

    _builder: object
    _callable_abi_metadata: MirCallableAbiMetadata
    @property
    def _func_cache(self) -> dict[str, object]: ...
    @property
    def _hir_class_map(self) -> dict[str, HirClass]: ...
    @property
    def _hir_protocol_map(self) -> dict[str, HirProtocol]: ...
    _int8: object
    _module_name: str
    _vref_type: object
    _void: object

    # Provider IR construction and inspection capabilities.
    def _adjust_class_pointer(
        self,
        pointer: VrefIRValueLike,
        actual_name: str | None,
        target_name: str | None,
    ) -> VrefIRValueLike: ...
    def _alloca(self, typ: object, *, name: str = "") -> VrefIRValueLike: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
    ) -> VrefIRValueLike: ...
    def _bitcast_value(
        self,
        value: object,
        target_type: object,
    ) -> VrefIRValueLike: ...
    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = "",
    ) -> VrefIRValueLike: ...
    def _clean_callable_storage_abi(
        self, hir_type: HirType | None
    ) -> CallableStorageAbi | None: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> VrefIRValueLike: ...
    def _const(self, typ: object, value: object) -> VrefIRValueLike: ...
    def _create_function_from_type(
        self,
        name: str,
        function_type: object,
    ) -> VrefIRFunctionLike: ...
    def _extract_value(
        self,
        aggregate: object,
        index: int,
        *,
        name: str = "",
    ) -> VrefIRValueLike: ...
    def _fn_type(
        self, return_type: object, argument_types: Iterable[object] = ()
    ) -> object: ...
    def _function_arg_types(self, function: object) -> tuple[object, ...]: ...
    def _function_args(
        self,
        function: object,
    ) -> tuple[VrefIRValueLike, ...]: ...
    def _function_return_type(self, function: object) -> object: ...
    def _function_type_return_type(self, function_type: object) -> object: ...
    def _get_global(self, name: str) -> VrefIRFunctionLike: ...
    def _insert_value(
        self,
        aggregate: object,
        value: object,
        index: int,
        *,
        name: str = "",
    ) -> VrefIRValueLike: ...
    def _ir_builder_at(self, block: object) -> object: ...
    def _is_float_type(self, typ: object) -> bool: ...
    def _is_int_type(self, typ: object) -> bool: ...
    def _is_literal_struct_type(self, typ: object) -> bool: ...
    def _is_pointer_type(self, typ: object) -> bool: ...
    def _is_void_type(self, typ: object) -> bool: ...
    def _llvm_types_equivalent(self, left: object, right: object) -> bool: ...
    def _null(self, typ: object) -> VrefIRValueLike: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _ret(self, value: object) -> object: ...
    def _ret_void(self) -> object: ...
    def _set_linkage(self, value: object, linkage: str) -> None: ...
    def _store(self, value: object, pointer: object) -> object: ...
    def _unreachable(self) -> object: ...

    # Type layout, callable ABI, vtable and symbol capabilities.
    def _legacy_callable_type_for_clean_vref_rejection(
        self,
        hir_type: HirFuncType,
    ) -> object: ...
    def _llvm_clean_callable_type(self, hir_type: HirFuncType) -> object: ...
    def _llvm_clean_signature_type(self, hir_type: HirType) -> object: ...
    def _llvm_legacy_callable_type(self, hir_type: HirFuncType) -> object: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType,
        callable_storage_abi: CallableStorageAbi,
    ) -> object: ...
    def _type_name(self, hir_type: HirType | None) -> str | None: ...
    def _vtable_pointer(
        self,
        target_name: str,
        actual_name: str,
    ) -> VrefIRValueLike: ...

    # Interface identity and method-resolution responsibilities.
    def _class_chain(self, cls: HirClass | None) -> list[HirClass]: ...
    def _find_vref_actual_method(
        self,
        actual_cls: HirClass | None,
        interface_method: HirFunction,
    ) -> HirFunction | None: ...
    def _find_vref_actual_runtime_method(
        self,
        actual_cls: HirClass | None,
        interface_method: HirFunction,
    ) -> HirFunction | None: ...
    def _is_class_interface_method(self, method: HirFunction) -> bool: ...
    def _is_vref_interface_method(self, member: HirFunction) -> bool: ...
    def _is_vref_protocol_method(self, method: HirFunction) -> bool: ...
    def _method_accepts_interface_call(
        self,
        candidate: HirFunction,
        interface_method: HirFunction,
    ) -> bool: ...
    def _method_is_imported_dependency(self, method: HirFunction) -> bool: ...
    def _method_owner_name(self, method: HirFunction) -> str: ...
    def _method_symbol_name(self, owner_name: str, method: HirFunction) -> str: ...
    def _method_value_params(self, method: HirFunction) -> list[HirParam]: ...
    def _normalize_type_for_key(self, hir_type: HirType) -> HirType: ...
    def _protocol_default_for_interface_method(
        self,
        interface_method: HirFunction,
    ) -> HirFunction | None: ...
    def _protocol_for_vref_key(self, key: str) -> HirProtocol | None: ...
    def _protocol_default_self_value(
        self,
        default_method: HirFunction,
        actual_name: str,
        object_pointer: VrefIRValueLike,
    ) -> VrefIRValueLike: ...
    def _vref_actual_candidate_matches(
        self,
        candidate: HirFunction,
        interface_method: HirFunction,
    ) -> bool: ...
    def _vref_actual_inherits_interface_method_owner(
        self,
        actual_name: str,
        method: HirFunction,
    ) -> bool: ...
    def _vref_interface_methods(self, cls: HirClass | None) -> list[HirFunction]: ...
    def _class_for_vref_key(self, key: str) -> HirClass | None: ...
    def _vref_method_index(
        self,
        method: HirFunction,
        target_type: HirType | None = None,
    ) -> int: ...
    def _vref_interface_slot_key(
        self,
        method: HirFunction,
    ) -> VrefInterfaceSlotKey: ...
    def _vref_param_declared_type(self, parameter: HirParam) -> HirType | None: ...
    def _vref_param_type_matches(
        self,
        actual: HirType | None,
        expected: HirType | None,
    ) -> bool: ...
    def _vref_protocol_interface_methods(
        self,
        protocol_name: str,
    ) -> list[HirFunction]: ...
    def _vref_receiver_key(self, method: HirFunction) -> str: ...
    def _vref_runtime_method_can_replace_slot_instance(
        self,
        runtime_method: HirFunction,
        interface_method: HirFunction,
    ) -> bool: ...
    def _vref_symbol_slot_key(
        self,
        method: HirFunction,
    ) -> VrefInterfaceSlotKey | None: ...
    def _vref_type_key(self, hir_type: HirType | None) -> str: ...
    def _static_class_type_id(self, class_name: str) -> int: ...
    def _vref_unimplemented_stub(
        self,
        actual_name: str,
        interface_method: HirFunction,
    ) -> VrefIRValueLike: ...
    def _vref_wrapper_param_type(
        self,
        method: HirFunction,
        parameter_type: HirType | None,
        *,
        clean: bool,
        param_index: int,
    ) -> object: ...
    def _vref_wrapper_value_param_count(self, method: HirFunction) -> int: ...

    # Wrapper emission responsibilities.
    def _coerce_vref_tuple_wrapper_arg(
        self,
        argument: VrefIRValueLike,
        hir_type: HirTupleType,
        target_type: object,
        name: str,
    ) -> VrefIRValueLike | None: ...
    def _coerce_vref_wrapper_arg(
        self,
        argument: VrefIRValueLike,
        hir_type: HirType | None,
        target_type: object,
        name: str,
    ) -> VrefIRValueLike: ...
    def _coerce_vref_wrapper_return(
        self,
        result: VrefIRValueLike,
        hir_type: HirType | None,
        target_type: object,
        name: str,
    ) -> VrefIRValueLike: ...
    def _constant_from_hir_expr(
        self,
        expression: HirExpression,
        target_type: object,
    ) -> VrefIRValueLike: ...
    def _emit_vref_clean_wrapper_clean_target_call(
        self,
        wrapper: VrefIRFunctionLike,
        wrapper_name: str,
        real_function: VrefIRFunctionLike,
        arguments: Sequence[VrefIRValueLike],
        wrapper_type: object,
        return_type: HirType | None,
    ) -> None: ...
    def _is_legacy_callable_layout_to_clean_vref_boundary(
        self,
        value_type: object,
        hir_type: HirType | None,
        target_type: object,
    ) -> bool: ...
    def _vref_clean_wrapper(
        self,
        actual_name: str,
        interface_method: HirFunction,
    ) -> VrefIRValueLike: ...
    def _vref_clean_wrapper_function_type(self, method: HirFunction) -> object: ...
    def _vref_wrapper_for_abi(
        self,
        actual_name: str,
        interface_method: HirFunction,
    ) -> VrefIRValueLike: ...
