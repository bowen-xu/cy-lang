"""生成 callable、tuple、array 与 dict value 的 owned destructor。"""

from __future__ import annotations

from typing import cast

from cyc.codegen.call_codegen_contracts import reject_legacy_callable_value_generation
from cyc.codegen.container_cleanup_contracts import OwnedArrayDestructorMetadata
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ir_value_type,
)
from cyc.hir.nodes import HirArrayType, HirFuncType, HirListType, HirTupleType, HirType
from cyc.hir.type_identity import storage_abi_type_key
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["ContainerCleanupOwnedDestructorsMixin"]


class ContainerCleanupOwnedDestructorsMixin:
    """生成 callable、tuple、array 与 dict value 的 owned destructor。"""

    def _callable_dtor_for_type(
        self: ContainerCleanupHost,
        hir_type: HirFuncType,
        *,
        clean: bool,
    ) -> ContainerIRFunctionLike:
        """返回 zero-cost callable storage 的 destructor wrapper。"""

        if not clean:
            reject_legacy_callable_value_generation("callable destructor wrapper")
        identity = storage_abi_type_key(hir_type).stable_text()
        name = f"__cy_callable_clean_dtor_{abi_identity_hash(identity):016x}"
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
        """返回与 tuple recursive callable ABI 匹配的 destructor wrapper。"""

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
        name = f"__cy_tuple_dtor_{abi_identity_hash(identity):016x}"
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
        self._emit_tuple_destroy_for_ptr(
            tuple_ptr,
            hir_type,
            callable_storage_abi=callable_storage_abi,
            tuple_elem_callable_abis=tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
        )
        if not self._block_is_terminated():
            _ = self._ret_void()
        self._set_codegen_builder(saved_builder)
        return wrapper

    def _array_owned_dtor_for_type(
        self: ContainerCleanupHost,
        hir_type: HirArrayType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike:
        """返回与 fixed-size array storage ABI 匹配的 destructor wrapper。"""

        abi_key = (
            callable_storage_abi.describe() if callable_storage_abi is not None else ""
        )
        suffix = f"_{abi_key}" if abi_key else ""
        identity = storage_abi_type_key(hir_type).stable_text() + suffix
        name = f"__cy_array_dtor_{abi_identity_hash(identity):016x}"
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
        array_ptr = self._bitcast(
            raw,
            self._ptr_to(self._llvm_array_storage_type(hir_type, metadata)),
            name="array_ptr",
        )
        self._emit_array_element_dtors_prefix(
            array_ptr,
            hir_type,
            self._array_static_size(hir_type),
            metadata,
        )
        if not self._block_is_terminated():
            _ = self._ret_void()
        self._set_codegen_builder(saved_builder)
        return wrapper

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
        """仅在 key 已存在时析构即将被覆盖或删除的 dict value。"""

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
