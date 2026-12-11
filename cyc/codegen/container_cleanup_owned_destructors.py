"""Emit owned destructors for callable, tuple, array, and dict values."""

from __future__ import annotations

from typing import cast

from cyc.codegen.call_codegen_contracts import reject_legacy_callable_value_generation
from cyc.codegen.callable_storage_meta import array_element_callable_storage_abi
from cyc.codegen.container_cleanup_contracts import OwnedArrayDestructorMetadata
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
    ir_value_type,
)
from cyc.codegen.variant_codegen_contracts import (
    VariantInstructionMetadata,
    tuple_child_cleanup_metadata,
)
from cyc.hir.nodes import HirArrayType, HirFuncType, HirListType, HirTupleType, HirType
from cyc.hir.type_identity import storage_abi_type_key
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_models import (
    ArrayCleanupPayload,
    TupleCleanupPayload,
    VariantCleanupPayload,
)
from cyc.mir.ir import MirOperand
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["ContainerCleanupOwnedDestructorsMixin"]


class ContainerCleanupOwnedDestructorsMixin:
    """Emit owned destructors for callable, tuple, array, and dict values."""

    def _aggregate_cleanup_address(
        self: ContainerCleanupHost, operand: MirOperand
    ) -> ContainerIRValueLike:
        """Materialize an aggregate SSA value into a destructible slot, reusing an existing address if available."""
        value = self._get_operand(operand)
        if not self._is_pointer_type(ir_value_type(value)):
            slot = self._alloca(ir_value_type(value), name="aggregate_cleanup_value")
            _ = self._store(value, slot)
            value = slot
        return self._coerce_value_to_type(value, self._ptr_to(self._int8))

    def _aggregate_dtor_from_payload(
        self: ContainerCleanupHost,
        payload: TupleCleanupPayload | ArrayCleanupPayload | VariantCleanupPayload,
    ) -> ContainerIRFunctionLike:
        """Select a reusable destructor function by MIR aggregate type and callable ABI."""
        return self._aggregate_dtor_for_payload_mode(payload)

    def _aggregate_dtor_for_payload_mode(
        self: ContainerCleanupHost,
        payload: TupleCleanupPayload | ArrayCleanupPayload | VariantCleanupPayload,
    ) -> ContainerIRFunctionLike:
        """Return the destructor wrapper for an aggregate payload under the configured cleanup mode."""
        if "tuple_type" in payload:
            return self._tuple_owned_dtor_for_type(
                payload["tuple_type"],
                callable_storage_abi=payload["callable_storage_abi"],
                tuple_elem_callable_abis=payload["tuple_elem_callable_abis"],
                tuple_elem_list_elem_callable_abis=payload[
                    "tuple_elem_list_elem_callable_abis"
                ],
                tuple_elem_tuple_elem_callable_abis=payload[
                    "tuple_elem_tuple_elem_callable_abis"
                ],
                tuple_elem_dict_value_callable_abis=payload[
                    "tuple_elem_dict_value_callable_abis"
                ],
            )
        if "array_type" in payload:
            return self._array_owned_dtor_for_type(
                payload["array_type"],
                callable_storage_abi=payload["callable_storage_abi"],
                guarded_elements=payload.get("guarded_elements", False),
            )
        return self._dtor_wrapper_for_variant(
            payload["variant_type"],
            member_callable_storage_abis=payload["member_callable_storage_abis"],
        )

    def _callable_dtor_for_type(
        self: ContainerCleanupHost,
        hir_type: HirFuncType,
        *,
        clean: bool,
    ) -> ContainerIRFunctionLike:
        """Return the destructor wrapper for zero-cost callable storage."""

        if not clean:
            reject_legacy_callable_value_generation("callable destructor wrapper")
        identity = storage_abi_type_key(hir_type).stable_text()
        name = (
            f"__cy_callable_clean_dtor_{abi_identity_hash(identity):016x}"
            + self._cleanup_variant_suffix()
        )
        existing = self._func_cache.get(name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(name, self._void, [i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[name] = wrapper

        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._set_codegen_builder(self._ir_builder_at(block))
        raw = self._function_args(wrapper)[0]
        raw.name = "raw"
        callable_ptr = self._bitcast(
            raw,
            self._ptr_to(self._llvm_clean_callable_type(hir_type)),
            name="callable_ptr",
        )
        callable_value = self._load(callable_ptr, name="callable_value")
        self._emit_callable_free_value(callable_value, hir_type, clean=True)
        if not self._block_is_terminated():
            _ = self._ret_void()
        self._set_codegen_builder(saved_builder)
        return wrapper

    def _tuple_owned_dtor_for_type(
        self: ContainerCleanupHost,
        hir_type: HirTupleType,
        *,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike:
        """Return the destructor wrapper matching the tuple recursive callable ABI."""

        if callable_storage_abi is not None:
            abi_parts = [callable_storage_abi.describe()]
        else:
            abi_parts = [abi or "legacy" for abi in tuple_elem_callable_abis or ()]
            abi_parts.extend(
                f"list_{abi or 'legacy'}"
                for abi in tuple_elem_list_elem_callable_abis or ()
            )
            for inner_abis in tuple_elem_tuple_elem_callable_abis or ():
                abi_parts.append(
                    "tuple_" + "_".join(abi or "legacy" for abi in (inner_abis or ()))
                )
            abi_parts.extend(
                f"dict_{abi or 'legacy'}"
                for abi in tuple_elem_dict_value_callable_abis or ()
            )
        abi_key = "_".join(abi_parts)
        suffix = f"_{abi_key}" if abi_key else ""
        identity = storage_abi_type_key(hir_type).stable_text() + suffix
        name = (
            f"__cy_tuple_dtor_{abi_identity_hash(identity):016x}"
            + self._cleanup_variant_suffix()
        )
        existing = self._func_cache.get(name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(name, self._void, [i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[name] = wrapper

        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._set_codegen_builder(self._ir_builder_at(block))
        raw = self._function_args(wrapper)[0]
        raw.name = "raw"
        tuple_ptr = self._bitcast(
            raw,
            self._ptr_to(
                self._llvm_tuple_type_for_abi(
                    hir_type,
                    callable_storage_abi=callable_storage_abi,
                    elem_callable_abis=tuple_elem_callable_abis,
                    elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                )
            ),
            name="tuple_ptr",
        )
        actions: list[
            tuple[ContainerIRFunctionLike, ContainerIRFunctionLike, ContainerIRValueLike]
        ] = []
        for index in range(len(hir_type.elements) - 1, -1, -1):
            element_type = hir_type.elements[index]
            metadata = tuple_child_cleanup_metadata(
                index,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )

            def element_dtor(
                element_type: HirType = element_type,
                metadata: VariantInstructionMetadata = metadata,
            ) -> ContainerIRFunctionLike | None:
                return self._cleanup_fn_for_type(
                    element_type,
                    callable_storage_abi=metadata.get("callable_storage_abi"),
                    callable_abi=(
                        metadata.get("list_elem_callable_abi")
                        if isinstance(element_type, HirListType)
                        else metadata.get("callable_abi")
                    ),
                    tuple_elem_callable_abis=metadata.get("tuple_elem_callable_abis"),
                    dict_value_callable_abi=metadata.get("dict_value_callable_abi"),
                )

            dtor = element_dtor()
            if dtor is None:
                continue
            active_dtor = self._active_cleanup_variant(element_dtor) or dtor
            element_ptr = self._gep(
                tuple_ptr,
                [self._const_i32(0), self._const_i32(index)],
                name="tuple_destroy_elem_ptr",
            )
            arg = self._coerce_value_to_type(
                element_ptr, self._function_arg_types(dtor)[0]
            )
            actions.append((dtor, active_dtor, arg))
        self._emit_ordered_aggregate_dtors(wrapper, actions)
        if not self._block_is_terminated():
            _ = self._ret_void()
        self._set_codegen_builder(saved_builder)
        return wrapper

    def _array_owned_dtor_for_type(
        self: ContainerCleanupHost,
        hir_type: HirArrayType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        guarded_elements: bool = False,
    ) -> ContainerIRFunctionLike:
        """Return the destructor wrapper matching the fixed-size array storage ABI."""

        abi_key = (
            callable_storage_abi.describe() if callable_storage_abi is not None else ""
        )
        suffix = f"_{abi_key}" if abi_key else ""
        guarded_suffix = "_guarded" if guarded_elements else ""
        identity = storage_abi_type_key(hir_type).stable_text() + suffix
        name = (
            f"__cy_array_dtor_{abi_identity_hash(identity):016x}"
            + guarded_suffix
            + self._cleanup_variant_suffix()
        )
        existing = self._func_cache.get(name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(name, self._void, [i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[name] = wrapper

        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._set_codegen_builder(self._ir_builder_at(block))
        raw = self._function_args(wrapper)[0]
        raw.name = "raw"
        metadata = OwnedArrayDestructorMetadata(
            array_type=hir_type,
            callable_storage_abi=callable_storage_abi,
        )
        llvm_array_type = self._llvm_array_storage_type(hir_type, metadata)
        count = self._array_static_size(hir_type)
        element_abi = array_element_callable_storage_abi(hir_type, callable_storage_abi)

        def element_dtor() -> ContainerIRFunctionLike | None:
            return self._cleanup_fn_for_type(
                hir_type.inner, callable_storage_abi=element_abi
            )

        dtor = element_dtor()
        if dtor is not None and guarded_elements:
            active_dtor = self._active_cleanup_variant(element_dtor) or dtor
            pair_type = self._struct_type([i8_ptr, i8_ptr])
            desc_ptr = self._bitcast(
                raw, self._ptr_to(pair_type), name="array_guard_desc"
            )
            raw_array = self._load(
                self._gep(
                    desc_ptr,
                    [self._const_i32(0), self._const_i32(0)],
                    name="array_guard_arr_slot",
                ),
                name="array_guard_arr_raw",
            )
            raw_flags = self._load(
                self._gep(
                    desc_ptr,
                    [self._const_i32(0), self._const_i32(1)],
                    name="array_guard_flags_slot",
                ),
                name="array_guard_flags_raw",
            )
            array_ptr = self._bitcast(
                raw_array, self._ptr_to(llvm_array_type), name="array_ptr"
            )
            flags_ptr = self._bitcast(
                raw_flags,
                self._ptr_to(self._array_type(self._int1, count)),
                name="array_flags_ptr",
            )

            def _check_and_clear_flag(
                index: ContainerIRValueLike,
            ) -> ContainerIRValueLike:
                flag_ptr = self._gep(
                    flags_ptr,
                    [self._const_i64(0), index],
                    name="array_elem_flag_ptr",
                )
                is_init = self._load(flag_ptr, name="array_elem_is_init")
                _ = self._store(self._const_i1(False), flag_ptr)
                return is_init

            self._emit_indexed_cleanup_loop(
                self._const_i64(count),
                lambda index: self._bitcast(
                    self._gep(
                        array_ptr,
                        [self._const_i64(0), index],
                        name="del_array_elem",
                    ),
                    i8_ptr,
                    name="del_array_elem_raw",
                ),
                dtor,
                self._llvm_list_elem_type(
                    hir_type.inner,
                    callable_storage_abi=element_abi,
                ),
                "array_guarded_cleanup",
                lambda _active: None,
                active_dtor=active_dtor,
                may_unwind=True,
                check_initialized=_check_and_clear_flag,
            )
        elif dtor is not None:
            array_ptr = self._bitcast(
                raw,
                self._ptr_to(llvm_array_type),
                name="array_ptr",
            )
            active_dtor = self._active_cleanup_variant(element_dtor) or dtor
            actions: list[
                tuple[
                    ContainerIRFunctionLike,
                    ContainerIRFunctionLike,
                    ContainerIRValueLike,
                ]
            ] = []
            for index in range(count - 1, -1, -1):
                element_ptr = self._gep(
                    array_ptr,
                    [self._const_i32(0), self._const_i32(index)],
                    name="del_array_elem",
                )
                arg = self._coerce_value_to_type(
                    element_ptr, self._function_arg_types(dtor)[0]
                )
                actions.append((dtor, active_dtor, arg))
            self._emit_ordered_aggregate_dtors(wrapper, actions)
        if not self._block_is_terminated():
            _ = self._ret_void()
        self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_ordered_aggregate_dtors(
        self: ContainerCleanupHost,
        wrapper: ContainerIRFunctionLike,
        actions: list[
            tuple[ContainerIRFunctionLike, ContainerIRFunctionLike, ContainerIRValueLike]
        ],
        *,
        guard_flags: list[ContainerIRValueLike | None] | None = None,
    ) -> None:
        """Destroy aggregate members directly in order.

        All sub-destructors handle exceptions at their own exits without propagating them;
        when ``guard_flags`` is provided, each non-null flag is atomically cleared before
        destruction, and its previous value determines whether to skip the member.
        """
        if not actions:
            return
        flags: list[ContainerIRValueLike | None] = (
            guard_flags if guard_flags is not None else [None] * len(actions)
        )
        for index, (dtor, _, arg) in enumerate(actions):
            flag_ptr = flags[index]
            if flag_ptr is None:
                self._call_cleanup(dtor, [arg])
                continue
            run_block = self._append_basic_block(wrapper, f"aggregate_run_{index}")
            skip_block = self._append_basic_block(wrapper, f"aggregate_skip_{index}")
            is_init = self._load(flag_ptr, name=f"aggregate_init_{index}")
            _ = self._store(self._const_i1(False), flag_ptr)
            _ = self._cbranch(is_init, run_block, skip_block)
            self._position_at_end(run_block)
            self._call_cleanup(dtor, [arg])
            _ = self._branch(skip_block)
            self._position_at_end(skip_block)

    def _emit_dict_value_dtor_if_present(
        self: ContainerCleanupHost,
        dict_ptr: object,
        key_ptr: object,
        value_hir_type: HirType,
        name: str,
        *,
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
    ) -> None:
        """Destroy a dict value about to be overwritten or deleted only when the key already exists."""

        dtor = self._cleanup_fn_for_type(
            value_hir_type,
            callable_storage_abi=callable_storage_abi,
            callable_abi=(
                value_list_elem_callable_abi
                if isinstance(value_hir_type, HirListType)
                else value_callable_abi
            ),
            tuple_elem_callable_abis=value_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
        )
        if dtor is None:
            return
        contains = self._get_global("cy_dict_contains")
        has_value_i64 = self._call(
            contains,
            [dict_ptr, key_ptr],
            name=f"{name}_has_value",
        )
        has_value = self._icmp_unsigned(
            "!=",
            has_value_i64,
            self._const_i64(0),
            name=f"{name}_has_value_i1",
        )
        current_func = self._current_function()
        dtor_block = self._append_basic_block(current_func, f"{name}_dtor")
        done_block = self._append_basic_block(current_func, f"{name}_done")
        _ = self._cbranch(has_value, dtor_block, done_block)

        self._position_at_end(dtor_block)
        get_ref = self._get_global("cy_dict_get_ref")
        raw = self._call(get_ref, [dict_ptr, key_ptr], name=f"{name}_value_raw")
        value_ptr = self._bitcast(
            raw,
            self._ptr_to(
                self._llvm_dict_value_type(
                    value_hir_type,
                    callable_storage_abi=callable_storage_abi,
                    clean_callable=value_callable_abi == "clean",
                    tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                    tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
                )
            ),
            name=f"{name}_value",
        )
        dtor_arg_type = self._function_arg_types(dtor)[0]
        dtor_arg = raw if dtor_arg_type == self._ptr_to(self._int8) else value_ptr
        if ir_value_type(dtor_arg) != dtor_arg_type:
            dtor_arg = self._coerce_value_to_type(dtor_arg, dtor_arg_type)
        _ = self._call(dtor, [dtor_arg])
        _ = self._branch(done_block)

        self._position_at_end(done_block)
