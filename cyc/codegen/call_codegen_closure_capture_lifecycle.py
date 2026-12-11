"""Generate LLVM IR for copying and releasing closure captures."""

from __future__ import annotations

from typing import cast

from cyc.codegen.call_codegen_contracts import (
    CallableStorageAbi,
    ClosureCaptureMetadata,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    dict_value_callable_storage_abi,
    is_variant_family_type,
    list_element_callable_storage_abi,
    resolved_capture_type,
    set_element_callable_storage_abi,
    tuple_child_capture_metadata,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.target_layout import target_storage_size

__all__: list[str] = ["CallCodegenClosureCaptureLifecycleMixin"]


class CallCodegenClosureCaptureLifecycleMixin:
    """Encapsulate LLVM call emission for callable_lifecycle."""

    def _closure_capture_copy_fn(
        self: CallCodegenHost,
        hir_func: HirFunction,
        capture_types: list[object],
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRFunctionLike:
        """Return or generate the deep-copy callback for closure captures."""

        suffix = self._closure_capture_lifecycle_suffix(
            hir_func,
            capture_types,
            metadata,
        )
        fn_name = f"__cy_closure_copy_{hir_func.name}{suffix}"
        existing = self._func_cache.get(fn_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        i8_ptr = self._ptr_to(self._int8)
        fn_type = self._fn_type(i8_ptr, [i8_ptr])
        fn = self._create_function_from_type(fn_name, fn_type)
        self._set_linkage(fn, "internal")
        self._func_cache[fn_name] = fn

        saved_builder = self._builder
        block = self._append_basic_block(fn, "entry")
        self._set_codegen_builder(self._ir_builder_at(block))
        env_ptr = self._function_args(fn)[0]
        env_ptr.name = "env"
        env_type = self._closure_env_type(capture_types)
        size = target_storage_size(self, env_type)
        raw = self._call(
            self._get_global("cy_alloc"),
            [size, self._const_i64(8)],
            name="closure_env_copy_raw",
        )
        src = self._bitcast(
            env_ptr, self._ptr_to(env_type), name="closure_env_copy_src"
        )
        dst = self._bitcast(raw, self._ptr_to(env_type), name="closure_env_copy_dst")
        zero = self._const_i32(0)
        by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
        for idx, captured_decl in enumerate(hir_func.captured_vars):
            slot = self._gep(
                src, [zero, self._const_i32(idx + 2)], name="closure_copy_src_slot"
            )
            captured = self._load(slot, name="closure_copy_capture")
            if id(captured_decl) not in by_ref_ids:
                tuple_list_abis = (
                    self._closure_capture_tuple_elem_list_elem_callable_abis(
                        metadata,
                        idx,
                    )
                )
                tuple_tuple_abis = (
                    self._closure_capture_tuple_elem_tuple_elem_callable_abis(
                        metadata,
                        idx,
                    )
                )
                tuple_dict_abis = (
                    self._closure_capture_tuple_elem_dict_value_callable_abis(
                        metadata,
                        idx,
                    )
                )
                captured = self._closure_capture_copy_value(
                    captured,
                    resolved_capture_type(captured_decl),
                    callable_storage_abi=self._closure_capture_callable_storage_abi(
                        metadata, idx
                    ),
                    callable_abi=self._closure_capture_callable_abi(metadata, idx),
                    tuple_elem_callable_abis=self._closure_capture_tuple_elem_callable_abis(
                        metadata, idx
                    ),
                    tuple_elem_list_elem_callable_abis=tuple_list_abis,
                    tuple_elem_tuple_elem_callable_abis=tuple_tuple_abis,
                    tuple_elem_dict_value_callable_abis=tuple_dict_abis,
                )
            dst_slot = self._gep(
                dst, [zero, self._const_i32(idx + 2)], name="closure_copy_dst_slot"
            )
            _ = self._store(
                self._coerce_value_to_type(captured, capture_types[idx]), dst_slot
            )
        copy_slot = self._gep(
            dst, [zero, self._const_i32(0)], name="closure_copy_copy_fn"
        )
        _ = self._store(
            self._bitcast(fn, i8_ptr, name="closure_copy_copy_fn_ptr"), copy_slot
        )
        release_slot = self._gep(
            dst, [zero, self._const_i32(1)], name="closure_copy_release_fn"
        )
        release_fn = self._closure_capture_release_fn(
            hir_func,
            capture_types,
            metadata,
        )
        release_value = (
            self._null(i8_ptr)
            if release_fn is None
            else self._bitcast(release_fn, i8_ptr, name="closure_copy_release_fn_ptr")
        )
        _ = self._store(release_value, release_slot)
        _ = self._ret(raw)
        self._set_codegen_builder(saved_builder)
        return fn

    def _closure_capture_copy_value(
        self: CallCodegenHost,
        captured: ContainerIRValueLike,
        hir_type: HirType,
        name: str = "closure_copy",
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> ContainerIRValueLike:
        """Deep-copy a callable, container, tuple, or variant according to the capture type."""

        if isinstance(hir_type, HirFuncType):
            return self._emit_callable_copy_value(
                captured,
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        if isinstance(hir_type, HirListType):
            return self._clone_list_with_retained_values(
                captured,
                hir_type.inner,
                f"{name}_list",
                callable_storage_abi=list_element_callable_storage_abi(
                    callable_storage_abi
                ),
                elem_callable_abi=list_elem_callable_abi
                if isinstance(hir_type.inner, HirFuncType)
                else None,
                elem_tuple_elem_callable_abis=tuple_elem_callable_abis
                if isinstance(hir_type.inner, HirTupleType)
                else None,
            )
        if isinstance(hir_type, HirDictType):
            return self._emit_dict_copy_value(
                captured,
                hir_type,
                f"{name}_dict",
                callable_storage_abi=dict_value_callable_storage_abi(
                    callable_storage_abi
                ),
                value_callable_abi=dict_value_callable_abi
                if isinstance(hir_type.value, HirFuncType)
                else None,
                value_tuple_elem_callable_abis=tuple_elem_callable_abis
                if isinstance(hir_type.value, HirTupleType)
                else None,
            )
        if isinstance(hir_type, HirSetType):
            return self._emit_set_copy_value(
                captured,
                hir_type,
                f"{name}_set",
                callable_storage_abi=set_element_callable_storage_abi(
                    callable_storage_abi
                ),
            )
        if isinstance(hir_type, HirTupleType):
            return self._emit_closure_tuple_capture_copy(
                captured,
                hir_type,
                f"{name}_tuple",
                callable_storage_abi=callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
                else None,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
        if is_variant_family_type(hir_type):
            return self._emit_variant_copy_value(
                captured,
                hir_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    hir_type,
                    callable_storage_abi=callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "variant"
                    else None,
                ),
            )
        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        if cleanup_host._class_needs_owned_copy(hir_type):
            return cleanup_host._retain_class_for_value_boundary(captured, hir_type)
        return captured

    def _emit_closure_tuple_capture_copy(
        self: CallCodegenHost,
        tuple_value: ContainerIRValueLike,
        tuple_type: HirTupleType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike:
        """Recursively copy tuple capture members that require lifecycle management."""

        copied = tuple_value
        for index, element_type in enumerate(tuple_type.elements):
            elem_meta = tuple_child_capture_metadata(
                index,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=elem_callable_abis,
                elem_list_elem_callable_abis=elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=elem_dict_value_callable_abis,
            )
            if not self._closure_capture_needs_release(element_type):
                continue
            element = self._extract_value(copied, index, name=f"{name}_elem")
            retained = self._closure_capture_copy_value(
                element,
                element_type,
                f"{name}_elem_{index}",
                callable_storage_abi=elem_meta.callable_storage_abi,
                callable_abi=elem_meta.callable_abi,
                list_elem_callable_abi=elem_meta.list_elem_callable_abi,
                tuple_elem_callable_abis=elem_meta.tuple_elem_callable_abis,
                dict_value_callable_abi=elem_meta.dict_value_callable_abi,
            )
            copied = self._insert_value(copied, retained, index, name=f"{name}_value")
        return copied

    def _emit_closure_tuple_capture_release_from_slot(
        self: CallCodegenHost,
        tuple_ptr: ContainerIRValueLike,
        tuple_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> None:
        """Release tuple capture members with lifecycle ownership in reverse order."""

        for index, element_type in reversed(list(enumerate(tuple_type.elements))):
            elem_meta = tuple_child_capture_metadata(
                index,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=elem_callable_abis,
                elem_list_elem_callable_abis=elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=elem_dict_value_callable_abis,
            )
            if not self._closure_capture_needs_release(element_type):
                continue
            elem_ptr = self._gep(
                tuple_ptr,
                [self._const_i32(0), self._const_i32(index)],
                name="closure_tuple_capture_elem",
            )
            self._emit_closure_capture_release_from_slot(
                elem_ptr,
                element_type,
                callable_storage_abi=elem_meta.callable_storage_abi,
                callable_abi=elem_meta.callable_abi,
                list_elem_callable_abi=elem_meta.list_elem_callable_abi,
                tuple_elem_callable_abis=elem_meta.tuple_elem_callable_abis,
                dict_value_callable_abi=elem_meta.dict_value_callable_abi,
            )
