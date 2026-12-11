"""Generate LLVM IR for closure capture release callbacks and slot cleanup."""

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
    is_variant_family_type,
    resolved_capture_type,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)

__all__: list[str] = ["CallCodegenClosureCaptureReleaseMixin"]


class CallCodegenClosureCaptureReleaseMixin:
    """Encapsulate closure capture release callbacks and resource slot cleanup."""

    def _closure_capture_release_fn(
        self: CallCodegenHost,
        hir_func: HirFunction,
        capture_types: list[object],
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRFunctionLike | None:
        """Return or generate the release callback for closure captures."""

        by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
        releasable_captures = [
            captured
            for captured in hir_func.captured_vars
            if id(captured) not in by_ref_ids
            and self._closure_capture_needs_release(resolved_capture_type(captured))
        ]
        if not releasable_captures:
            return None
        releasable_ids = {id(captured) for captured in releasable_captures}
        suffix = self._closure_capture_lifecycle_suffix(
            hir_func,
            capture_types,
            metadata,
        )
        fn_name = f"__cy_closure_release_{hir_func.name}{suffix}"
        existing = self._func_cache.get(fn_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        fn_type = self._fn_type(self._void, [self._ptr_to(self._int8)])
        fn = self._create_function_from_type(fn_name, fn_type)
        self._set_linkage(fn, "internal")
        self._func_cache[fn_name] = fn

        saved_builder = self._builder
        block = self._append_basic_block(fn, "entry")
        self._set_codegen_builder(self._ir_builder_at(block))
        env_ptr = self._function_args(fn)[0]
        env_ptr.name = "env"
        env_typed = self._bitcast(
            env_ptr,
            self._ptr_to(self._closure_env_type(capture_types)),
            name="env_typed",
        )
        self._emit_closure_capture_releases(
            hir_func, env_typed, releasable_ids, metadata
        )
        if not self._block_is_terminated():
            _ = self._ret_void()
        self._set_codegen_builder(saved_builder)
        return fn

    def _emit_closure_capture_releases(
        self: CallCodegenHost,
        hir_func: HirFunction,
        env_typed: ContainerIRValueLike,
        releasable_ids: set[int],
        metadata: ClosureCaptureMetadata,
    ) -> None:
        """Emit release code under the current cleanup mode in capture declaration order."""

        zero = self._const_i32(0)
        for idx, captured_decl in enumerate(hir_func.captured_vars):
            if id(captured_decl) not in releasable_ids:
                continue
            slot = self._gep(
                env_typed,
                [zero, self._const_i32(idx + 2)],
                name="callable_capture_slot",
            )
            tuple_list_abis = self._closure_capture_tuple_elem_list_elem_callable_abis(
                metadata,
                idx,
            )
            tuple_tuple_abis = (
                self._closure_capture_tuple_elem_tuple_elem_callable_abis(
                    metadata,
                    idx,
                )
            )
            tuple_dict_abis = self._closure_capture_tuple_elem_dict_value_callable_abis(
                metadata,
                idx,
            )
            self._emit_closure_capture_release_from_slot(
                slot,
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

    def _closure_capture_needs_release(
        self: CallCodegenHost, hir_type: HirType
    ) -> bool:
        """Report whether a capture type owns resources that require release."""

        if isinstance(hir_type, HirFuncType):
            return True
        if isinstance(hir_type, (HirListType, HirDictType, HirSetType)):
            return True
        if is_variant_family_type(hir_type):
            return self._variant_member_type_needs_cleanup(hir_type)
        if isinstance(hir_type, HirTupleType):
            return any(
                self._closure_capture_needs_release(element)
                for element in hir_type.elements
            )
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._class_types
        ):
            cleanup_host = cast(ContainerCleanupHost, cast(object, self))
            return cleanup_host._class_dtor_for_type(hir_type) is not None
        return False

    def _emit_closure_capture_release_from_slot(
        self: CallCodegenHost,
        slot: ContainerIRValueLike,
        hir_type: HirType,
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
    ) -> None:
        if isinstance(hir_type, HirFuncType):
            captured = self._load(slot, name="callable_capture_value")
            self._emit_callable_free_value(
                captured,
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
            return
        if isinstance(hir_type, HirListType):
            captured = self._load(slot, name="callable_capture_list")
            self._emit_container_free_value(
                captured,
                "list",
                hir_type,
                callable_storage_abi=callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "list"
                else None,
                elem_callable_abi=list_elem_callable_abi
                if isinstance(hir_type.inner, HirFuncType)
                else None,
                elem_tuple_elem_callable_abis=tuple_elem_callable_abis
                if isinstance(hir_type.inner, HirTupleType)
                else None,
            )
            return
        if isinstance(hir_type, HirDictType):
            captured = self._load(slot, name="callable_capture_dict")
            self._emit_container_free_value(
                captured,
                "dict",
                hir_type,
                callable_storage_abi=callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "dict_value"
                else None,
                value_callable_abi=dict_value_callable_abi
                if isinstance(hir_type.value, HirFuncType)
                else None,
                value_tuple_elem_callable_abis=tuple_elem_callable_abis
                if isinstance(hir_type.value, HirTupleType)
                else None,
            )
            return
        if isinstance(hir_type, HirSetType):
            captured = self._load(slot, name="callable_capture_set")
            self._emit_container_free_value(
                captured,
                "set",
                hir_type,
                callable_storage_abi=callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "set"
                else None,
            )
            return
        if is_variant_family_type(hir_type):
            self._emit_variant_destroy_for_ptr(
                slot,
                hir_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    hir_type,
                    callable_storage_abi=callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "variant"
                    else None,
                ),
            )
            return
        if isinstance(hir_type, HirTupleType):
            self._emit_closure_tuple_capture_release_from_slot(
                slot,
                hir_type,
                callable_storage_abi=callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
                else None,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            return
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._class_types
        ):
            cleanup_host = cast(ContainerCleanupHost, cast(object, self))
            dtor = cleanup_host._class_dtor_for_type(hir_type)
            if dtor is not None:
                arg = self._coerce_value_to_type(
                    slot, self._function_arg_types(dtor)[0]
                )
                cleanup_host._call_cleanup(dtor, [arg])
