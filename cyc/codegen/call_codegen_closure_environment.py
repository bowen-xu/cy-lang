"""Resolve closure capture ABI and emit environment storage."""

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
    HirUnresolvedType,
    dict_value_callable_storage_abi,
    is_variant_family_type,
    list_element_callable_storage_abi,
    resolved_capture_type,
    set_element_callable_storage_abi,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRValueLike,
    ir_value_type,
    optional_ir_pointer_pointee,
)
from cyc.codegen.target_layout import target_storage_size

__all__: list[str] = ["CallCodegenClosureEnvironmentMixin"]


class CallCodegenClosureEnvironmentMixin:
    """Encapsulate LLVM call emission for closure_metadata."""

    def _closure_env_type(self: CallCodegenHost, capture_types: list[object]) -> object:
        """Build the environment layout with a copy/release header followed by capture fields."""

        return self._struct_type(
            [self._ptr_to(self._int8), self._ptr_to(self._int8), *capture_types]
        )

    def _allocate_closure_env(
        self: CallCodegenHost,
        hir_func: HirFunction,
        captured_values: list[ContainerIRValueLike],
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRValueLike:
        """Allocate the closure environment and store lifecycle callbacks and captures."""

        capture_types = self._closure_capture_types(hir_func, metadata)
        if not capture_types:
            return self._null(self._ptr_to(self._int8))
        env_type = self._closure_env_type(capture_types)
        env_size = target_storage_size(self, env_type)
        raw = self._call(
            self._get_global("cy_alloc"),
            [env_size, self._const_i64(8)],
            name="closure_env_raw",
        )
        env = self._bitcast(raw, self._ptr_to(env_type), name="closure_env")
        zero = self._const_i32(0)
        copy_slot = self._gep(env, [zero, self._const_i32(0)], name="closure_copy_fn")
        copy_fn = self._closure_capture_copy_fn(hir_func, capture_types, metadata)
        copy_value = self._bitcast(
            copy_fn, self._ptr_to(self._int8), name="closure_copy_fn_ptr"
        )
        _ = self._store(copy_value, copy_slot)
        release_slot = self._gep(
            env, [zero, self._const_i32(1)], name="closure_release_fn"
        )
        release_fn = self._closure_capture_release_fn(hir_func, capture_types, metadata)
        if release_fn is None:
            release_value = self._null(self._ptr_to(self._int8))
        else:
            release_value = self._bitcast(
                release_fn, self._ptr_to(self._int8), name="closure_release_fn_ptr"
            )
        _ = self._store(release_value, release_slot)
        by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
        for idx, value in enumerate(captured_values):
            slot = self._gep(
                env, [zero, self._const_i32(idx + 2)], name=f"closure_capture_{idx}"
            )
            captured_decl = (
                hir_func.captured_vars[idx]
                if idx < len(hir_func.captured_vars)
                else None
            )
            if captured_decl is not None and id(captured_decl) not in by_ref_ids:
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
                value = self._closure_capture_store_value(
                    value,
                    resolved_capture_type(captured_decl),
                    capture_types[idx],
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
            _ = self._store(self._coerce_value_to_type(value, capture_types[idx]), slot)
        return raw

    def _closure_capture_store_value(
        self: CallCodegenHost,
        value: ContainerIRValueLike,
        hir_type: HirType,
        capture_type: object,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike:
        """Copy a value according to the capture type and convert it to the environment field layout."""

        if isinstance(hir_type, HirFuncType):
            return self._emit_callable_copy_value(
                value,
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._class_types
        ):
            if self._llvm_types_equivalent(
                optional_ir_pointer_pointee(ir_value_type(value)),
                capture_type,
            ):
                value = self._load(value, name="closure_capture_class_value")
            cleanup_host = cast(ContainerCleanupHost, cast(object, self))
            if cleanup_host._class_needs_owned_copy(hir_type):
                return cleanup_host._retain_class_for_value_boundary(value, hir_type)
            return value
        if isinstance(hir_type, HirListType):
            return self._clone_list_with_retained_values(
                value,
                hir_type.inner,
                "closure_capture_list",
                callable_storage_abi=list_element_callable_storage_abi(
                    callable_storage_abi
                ),
            )
        if isinstance(hir_type, HirDictType):
            return self._emit_dict_copy_value(
                value,
                hir_type,
                "closure_capture_dict",
                callable_storage_abi=dict_value_callable_storage_abi(
                    callable_storage_abi
                ),
            )
        if isinstance(hir_type, HirSetType):
            return self._emit_set_copy_value(
                value,
                hir_type,
                "closure_capture_set",
                callable_storage_abi=set_element_callable_storage_abi(
                    callable_storage_abi
                ),
            )
        if isinstance(hir_type, HirTupleType):
            if optional_ir_pointer_pointee(ir_value_type(value)) is not None:
                value = self._load(value, name="closure_capture_tuple_value")
            return self._emit_closure_tuple_capture_copy(
                value,
                hir_type,
                "closure_capture_tuple",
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
            if optional_ir_pointer_pointee(ir_value_type(value)) is not None:
                value = self._load(value, name="closure_capture_variant_value")
            return self._emit_variant_copy_value(
                value,
                hir_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    hir_type,
                    callable_storage_abi=callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "variant"
                    else None,
                ),
            )
        return value
