"""Declare static host capabilities consumed by calls codegen modules."""

from collections.abc import Iterable, Sequence
from typing import Protocol, TypeGuard

from cyc.codegen.call_codegen_contracts import (
    CallArgument,
    ClosureCaptureMetadata,
    GroundedFunction,
)
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRPhiLike,
    ContainerIRValueLike,
)
from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.callable_dispatch import CallableUnionDispatch, CallableUnionDispatchCase
from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    HirVariantType,
)
from cyc.hir.statement_nodes import HirVarDecl
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupContainerKind
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar

__all__: list[str] = ["CallCodegenHost"]

class CallCodegenHost(Protocol):
    """Declare IR and ABI capabilities consumed by calls fragments from composite codegen."""

    _builder: object
    @property
    def _class_types(self) -> dict[str, object]: ...
    @property
    def _func_cache(self) -> dict[str, object]: ...
    @property
    def _global_strs(self) -> list[ContainerIRValueLike]: ...
    @property
    def _grounding(self) -> GroundingSpace: ...
    _int1: object
    _int8: object
    _int64: object
    _mir_function_cache: dict[str, MirFunction]
    _str_llvm_type: object
    _void: object

    def _set_codegen_builder(self, builder: object) -> None: ...
    # Provider IR construction and inspection capabilities.
    def _abi_sizeof(self, typ: object) -> int: ...
    def _add(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike: ...
    def _alloca(
        self, typ: object, *, name: str = "", builder: object | None = None
    ) -> ContainerIRValueLike: ...
    def _and_(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _array_type(self, elem_type: object, count: int) -> object: ...
    def _bind_mir_var(self, variable: MirVar, value: object) -> object: ...
    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike: ...
    def _block_is_terminated(self, block: object | None = None) -> bool: ...
    def _branch(self, block: object, *, builder: object | None = None) -> object: ...
    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike: ...
    def _cbranch(
        self,
        condition: object,
        true_block: object,
        false_block: object,
        *,
        builder: object | None = None,
    ) -> object: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> ContainerIRValueLike: ...
    def _const(self, typ: object, value: object) -> ContainerIRValueLike: ...
    def _const_i1(self, value: bool | int) -> ContainerIRValueLike: ...
    def _const_i32(self, value: int) -> ContainerIRValueLike: ...
    def _const_i64(self, value: int) -> ContainerIRValueLike: ...
    def _create_function_from_type(
        self,
        name: str,
        function_type: object,
    ) -> ContainerIRFunctionLike: ...
    def _current_block(self) -> object: ...
    def _current_function(
        self, *, builder: object | None = None
    ) -> ContainerIRFunctionLike: ...
    def _extract_value(
        self,
        aggregate: object,
        index: int,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike: ...
    def _find_global(self, name: str) -> object | None: ...
    def _fn_type(
        self, return_type: object, argument_types: Iterable[object] = ()
    ) -> object: ...
    def _function_arg_types(self, function: object) -> tuple[object, ...]: ...
    def _function_args(
        self,
        function: object,
    ) -> tuple[ContainerIRValueLike, ...]: ...
    def _function_return_type(self, function: object) -> object: ...
    def _function_type_arg_types(
        self,
        function_type: object,
    ) -> tuple[object, ...]: ...
    def _function_type_return_type(self, function_type: object) -> object: ...
    def _gep(
        self,
        pointer: object,
        indices: Iterable[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _get_global(
        self, name: str, *, module: object | None = None
    ) -> ContainerIRFunctionLike: ...
    def _get_operand(self, operand: MirOperand | None) -> ContainerIRValueLike: ...
    def _global_variable(self, name: str, typ: object) -> ContainerIRValueLike: ...
    def _icmp_signed(
        self,
        operator: str,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike: ...
    def _icmp_unsigned(
        self,
        operator: str,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike: ...
    def _insert_value(
        self,
        aggregate: object,
        value: object,
        index: int,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike: ...
    def _ir_builder_at(self, block: object) -> object: ...
    def _is_function_value(
        self,
        value: object | None,
    ) -> TypeGuard[ContainerIRFunctionLike]: ...
    def _is_void_type(self, typ: object) -> bool: ...
    def _load(
        self,
        pointer: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _mark_unsigned(self, value: object, hir_type: HirType | None) -> None: ...
    def _not_(self, value: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _null(self, typ: object) -> ContainerIRValueLike: ...
    def _or_(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _phi(self, typ: object, *, name: str = "") -> ContainerIRPhiLike: ...
    def _position_at_end(
        self, block: object, *, builder: object | None = None
    ) -> None: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _ptrtoint(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _ret(self, value: object) -> object: ...
    def _ret_void(self, *, builder: object | None = None) -> object: ...
    def _select(
        self,
        condition: object,
        true_value: object,
        false_value: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike: ...
    def _set_global_constant(self, global_value: object, is_constant: bool) -> None: ...
    def _set_initializer(self, global_value: object, initializer: object) -> None: ...
    def _set_linkage(self, value: object, linkage: str) -> None: ...
    def _shl(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _store(
        self, value: object, pointer: object, *, builder: object | None = None
    ) -> object: ...
    def _struct_type(self, elements: Iterable[object]) -> object: ...
    def _sub(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike: ...
    def _unreachable(self) -> object: ...
    def _urem(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _zero_llvm_constant(self, typ: object) -> ContainerIRValueLike: ...
    def _zext(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...

    # Type-layout, callable ABI and cross-feature lifecycle capabilities.
    def _attach_clean_callable_function_type(
        self,
        code_pointer: object,
        hir_type: HirFuncType,
        *,
        name: str,
    ) -> tuple[ContainerIRValueLike, object]: ...
    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...
    def _callable_value_uses_clean_abi(self, value: MirVar | None) -> bool: ...
    def _class_destructor_function(self, class_name: str) -> object | None: ...
    def _clone_list_with_retained_values(
        self,
        list_ptr: ContainerIRValueLike,
        elem_hir_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...
    def _define_inline_builtin(
        self,
        grounded: GroundedFunction,
    ) -> ContainerIRFunctionLike: ...
    def _emit_container_free_value(
        self,
        ptr: object,
        kind: CleanupContainerKind,
        container_type: HirType,
        *,
        elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...
    def _emit_dict_copy_value(
        self,
        dict_pointer: ContainerIRValueLike,
        dict_type: HirDictType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_set_copy_value(
        self,
        set_pointer: ContainerIRValueLike,
        set_type: HirSetType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_variant_copy_value(
        self,
        value: ContainerIRValueLike,
        hir_type: HirType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_variant_destroy_for_ptr(
        self,
        pointer: ContainerIRValueLike,
        hir_type: HirType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> None: ...
    def _is_unsigned_type(self, hir_type: HirType | None) -> bool: ...
    def _llvm_clean_callable_type(self, hir_type: HirFuncType) -> object: ...
    def _llvm_clean_function_type(self, hir_type: HirFuncType) -> object: ...
    def _llvm_param_type(self, hir_type: HirType) -> object: ...
    def _llvm_tuple_type_for_abi(
        self,
        hir_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        elem_ref_inner_callable_abis: tuple[str | None, ...] | None = None,
    ) -> object: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _llvm_types_equivalent(self, left: object, right: object) -> bool: ...
    def _llvm_variant_member_value_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> object: ...
    def _llvm_variant_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> object: ...
    def _retain_array_for_value_boundary(
        self,
        value: ContainerIRValueLike,
        array_type: HirArrayType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike: ...
    def _retain_dict_for_value_boundary(
        self,
        dict_pointer: ContainerIRValueLike,
        dict_type: HirDictType,
        source_var: MirVar | None = None,
    ) -> ContainerIRValueLike: ...
    def _retain_list_for_value_boundary(
        self,
        list_ptr: ContainerIRValueLike,
        list_type: HirListType,
        source_var: MirVar | None = None,
    ) -> ContainerIRValueLike: ...
    def _retain_set_for_value_boundary(
        self,
        set_pointer: ContainerIRValueLike,
        set_type: HirSetType,
        source_var: MirVar | None = None,
    ) -> ContainerIRValueLike: ...
    def _retain_tuple_for_value_boundary(
        self,
        tuple_value: ContainerIRValueLike,
        tuple_type: HirTupleType,
        source_var: MirVar | None = None,
    ) -> ContainerIRValueLike: ...
    def _retain_variant_for_value_boundary(
        self,
        variant_value: ContainerIRValueLike,
        variant_type: HirType,
        source_var: MirVar | None = None,
    ) -> ContainerIRValueLike: ...
    def _variant_member_callable_storage_abis(
        self,
        variant_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> tuple[CallableStorageAbi | None, ...] | None: ...
    def _variant_member_type_needs_cleanup(self, hir_type: HirType) -> bool: ...

    # Calls-family responsibilities consumed across implementation modules.
    def _emit_call_instr(self, instr: MirInstr) -> bool: ...
    def _emit_callable_copy(self, instr: MirInstr) -> None: ...
    def _emit_callable_copy_value(
        self,
        callable_value: ContainerIRValueLike,
        callable_type: HirFuncType | None = None,
        *,
        clean: bool,
    ) -> ContainerIRValueLike: ...
    def _emit_callable_free(self, instr: MirInstr) -> None: ...
    def _emit_callable_free_value(
        self,
        callable_value: ContainerIRValueLike,
        callable_type: HirFuncType | None = None,
        *,
        clean: bool,
    ) -> None: ...
    def _emit_function_ptr_value(
        self,
        instr: MirInstr,
        args_raw: list[CallArgument],
    ) -> None: ...
    def _emit_closure_value(
        self,
        instr: MirInstr,
        args_raw: list[CallArgument],
    ) -> None: ...
    def _emit_grounded_call(
        self,
        instr: MirInstr,
        grounded: GroundedFunction,
        arguments: list[CallArgument],
    ) -> None: ...
    def _emit_indirect_function_call(
        self,
        instr: MirInstr,
        args_raw: list[CallArgument],
    ) -> None: ...
    def _emit_llvm_function_call(
        self,
        instr: MirInstr,
        function: ContainerIRFunctionLike,
        arguments: list[CallArgument],
    ) -> None: ...
    def _emit_print_call(self, args_raw: list[CallArgument]) -> None: ...
    def _emit_str_literal_call(
        self,
        instr: MirInstr,
        args_raw: list[CallArgument],
    ) -> None: ...
    def _emit_str_len(self, instr: MirInstr) -> None: ...
    def _emit_str_byte_at(self, instr: MirInstr) -> None: ...
    def _emit_str_byte_slice(self, instr: MirInstr) -> None: ...
    def _emit_str_codepoint_at(self, instr: MirInstr) -> None: ...
    def _emit_str_codepoint_len(self, instr: MirInstr) -> None: ...
    def _emit_str_grapheme_len(self, instr: MirInstr) -> None: ...
    def _emit_closure_env_copy(
        self,
        env_ptr: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _emit_closure_env_destroy(
        self,
        env_ptr: ContainerIRValueLike,
        name: str,
    ) -> None: ...
    def _emit_closure_env_release_callback(
        self,
        env_ptr: ContainerIRValueLike,
        name: str,
    ) -> None: ...
    def _callable_clean_thunk(
        self,
        fn_name: str,
        hir_func: HirFunction | None,
        func_type: HirFuncType,
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRFunctionLike: ...
    def _callable_clean_thunk_for_target(
        self,
        fn_name: str,
        hir_func: HirFunction | None,
        func_type: HirFuncType,
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRFunctionLike: ...
    def _adapt_callable_thunk_return(
        self,
        value: ContainerIRValueLike,
        hir_func: HirFunction | None,
        func_type: HirFuncType,
    ) -> ContainerIRValueLike: ...
    def _normalize_callable_thunk_variant_return(
        self,
        hir_type: HirType | None,
    ) -> HirVariantType | None: ...
    def _variant_return_member_index(
        self,
        variant_type: HirVariantType,
        source_type: HirType,
    ) -> int | None: ...
    def _callable_thunk_return_type_key(self, hir_type: HirType) -> str: ...
    def _call_argument_value(
        self,
        argument: CallArgument,
        target_type: object | None,
    ) -> ContainerIRValueLike: ...
    def _mark_return_value_owned(self, destination: MirVar) -> None: ...
    def _closure_by_ref_capture_storage_abi(
        self,
        source_var: MirVar | None,
        source_storage_abi: CallableStorageAbi | None,
    ) -> CallableStorageAbi | None: ...
    def _closure_capture_store_value(
        self,
        value: ContainerIRValueLike,
        hir_type: HirType,
        capture_type: object,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike: ...
    def _closure_capture_copy_value(
        self,
        captured: ContainerIRValueLike,
        hir_type: HirType,
        name: str = "closure_copy",
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_callable_union_case_call(
        self,
        thunk: ContainerIRFunctionLike,
        case: CallableUnionDispatchCase[HirFunction, HirType],
        func_type: HirFuncType,
        hir_func: HirFunction | None,
        positions: tuple[int, ...],
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRValueLike: ...
    def _coerce_callable_union_arg(
        self,
        arg: ContainerIRValueLike,
        target_type: object,
    ) -> ContainerIRValueLike: ...
    def _extract_callable_union_arg(
        self,
        variant_value: ContainerIRValueLike,
        member_type: HirType,
    ) -> ContainerIRValueLike: ...
    def _load_str_byte_i64(
        self,
        ptr: ContainerIRValueLike,
        index: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _byte_in_range(
        self,
        value: ContainerIRValueLike,
        low: int,
        high: int,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _is_utf8_continuation(
        self,
        value: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _utf8_special_range_ok(
        self,
        first: ContainerIRValueLike,
        second: ContainerIRValueLike,
        is_ascii: ContainerIRValueLike,
        is_two: ContainerIRValueLike,
        is_three: ContainerIRValueLike,
        is_four: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _codepoint_in_range(
        self,
        codepoint: ContainerIRValueLike,
        low: int,
        high: int,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _codepoint_in_any_range(
        self,
        codepoint: ContainerIRValueLike,
        ranges: Sequence[tuple[int, int, str]],
        name: str,
    ) -> ContainerIRValueLike: ...
    def _trap_if_condition(
        self,
        cond: ContainerIRValueLike,
        name: str,
    ) -> None: ...
    def _call_arg_mixes_legacy_callable_value_with_clean_param(
        self,
        arg: MirVar,
        target_type: object | None,
    ) -> bool: ...
    def _closure_capture_metadata(
        self,
        hir_func: HirFunction,
        capture_sources: list[CallArgument],
    ) -> ClosureCaptureMetadata: ...
    def _closure_capture_callable_abi(
        self,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> str | None: ...
    def _closure_capture_callable_storage_abi(
        self,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> CallableStorageAbi | None: ...
    def _closure_capture_tuple_elem_callable_abis(
        self,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> tuple[str | None, ...] | None: ...
    def _closure_capture_tuple_elem_list_elem_callable_abis(
        self,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> tuple[str | None, ...] | None: ...
    def _closure_capture_tuple_elem_tuple_elem_callable_abis(
        self,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None: ...
    def _closure_capture_tuple_elem_dict_value_callable_abis(
        self,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> tuple[str | None, ...] | None: ...
    def _closure_capture_lifecycle_suffix(
        self,
        hir_func: HirFunction,
        capture_types: list[object],
        metadata: ClosureCaptureMetadata,
    ) -> str: ...
    def _closure_capture_types(
        self,
        hir_func: HirFunction | None,
        metadata: ClosureCaptureMetadata,
    ) -> list[object]: ...
    def _closure_env_type(self, capture_types: list[object]) -> object: ...
    def _allocate_closure_env(
        self,
        hir_func: HirFunction,
        captured_values: list[ContainerIRValueLike],
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRValueLike: ...
    def _closure_capture_copy_fn(
        self,
        hir_func: HirFunction,
        capture_types: list[object],
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRFunctionLike: ...
    def _closure_capture_release_fn(
        self,
        hir_func: HirFunction,
        capture_types: list[object],
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRFunctionLike | None: ...
    def _closure_capture_needs_release(self, hir_type: HirType) -> bool: ...
    def _emit_closure_capture_releases(
        self,
        hir_func: HirFunction,
        env_typed: ContainerIRValueLike,
        releasable_ids: set[int],
        metadata: ClosureCaptureMetadata,
    ) -> None: ...
    def _emit_closure_capture_release_from_slot(
        self,
        slot: ContainerIRValueLike,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> None: ...
    def _emit_closure_tuple_capture_copy(
        self,
        tuple_value: ContainerIRValueLike,
        tuple_type: HirTupleType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_closure_tuple_capture_release_from_slot(
        self,
        tuple_ptr: ContainerIRValueLike,
        tuple_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> None: ...
    def _closure_capture_call_arg(
        self,
        slot: ContainerIRValueLike,
        captured_decl: HirVarDecl | None,
        capture_type: object,
        target_arg_type: object | None,
        by_ref_ids: set[int],
        name: str,
    ) -> ContainerIRValueLike: ...
    def _callable_union_dispatch(
        self,
        hir_func: HirFunction | None,
        func_type: HirFuncType,
    ) -> CallableUnionDispatch[HirFunction, HirType] | None: ...
    def _emit_callable_union_dispatch_thunk(
        self,
        thunk: ContainerIRFunctionLike,
        dispatch: CallableUnionDispatch[HirFunction, HirType],
        func_type: HirFuncType,
        hir_func: HirFunction | None,
        metadata: ClosureCaptureMetadata,
    ) -> None: ...
    def _decode_utf8_codepoint(
        self,
        ptr: ContainerIRValueLike,
        index: ContainerIRValueLike,
        length: ContainerIRValueLike,
        name: str,
    ) -> tuple[ContainerIRValueLike, ContainerIRValueLike]: ...
    def _trap_if_str_range_invalid(
        self,
        start: ContainerIRValueLike,
        stop: ContainerIRValueLike,
        length: ContainerIRValueLike,
        *,
        allow_equal_stop: bool,
        name: str,
    ) -> None: ...
    def _is_grapheme_extend_codepoint(
        self,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _is_regional_indicator_codepoint(
        self,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _is_grapheme_control_codepoint(
        self,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _is_grapheme_cr_codepoint(
        self,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _is_grapheme_lf_codepoint(
        self,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _is_extended_pictographic_codepoint(
        self,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _is_grapheme_prepend_codepoint(
        self,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _is_grapheme_zwj_codepoint(
        self,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _is_grapheme_incb_consonant_codepoint(
        self,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _is_grapheme_incb_extend_codepoint(
        self,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _is_grapheme_incb_linker_codepoint(
        self,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _next_grapheme_incb_state(
        self,
        previous: ContainerIRValueLike,
        is_consonant: ContainerIRValueLike,
        is_extend: ContainerIRValueLike,
        is_linker: ContainerIRValueLike,
        starts_cluster: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _hangul_grapheme_category(
        self,
        codepoint: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _hangul_no_break(
        self,
        previous: ContainerIRValueLike,
        current: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
