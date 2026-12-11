"""Resolve callable ABI metadata and environment layout for closure captures."""

from __future__ import annotations

from cyc.codegen.call_codegen_contracts import (
    CallableStorageAbi,
    CallArgument,
    ClosureCaptureMetadata,
    HirFunction,
    HirFuncType,
    HirRefType,
    HirTupleType,
    MirVar,
    abi_identity_hash,
    is_variant_family_type,
    resolved_capture_type,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_runtime_contracts import (
    container_lifecycle_callable_metadata,
)
from cyc.hir.type_identity import storage_abi_type_key

__all__: list[str] = ["CallCodegenClosureMetadataMixin"]


class CallCodegenClosureMetadataMixin:
    """Encapsulate closure capture metadata and ABI layout resolution."""

    def _closure_capture_metadata(
        self: CallCodegenHost,
        hir_func: HirFunction,
        capture_sources: list[CallArgument],
    ) -> ClosureCaptureMetadata:
        """Construct immutable recursive callable ABI metadata from a capture source."""

        callable_abis: list[str | None] = []
        tuple_elem_callable_abis: list[tuple[str | None, ...] | None] = []
        tuple_elem_list_elem_callable_abis: list[tuple[str | None, ...] | None] = []
        tuple_elem_tuple_elem_callable_abis: list[
            tuple[tuple[str | None, ...] | None, ...] | None
        ] = []
        tuple_elem_dict_value_callable_abis: list[tuple[str | None, ...] | None] = []
        callable_storage_abis: list[CallableStorageAbi | None] = []
        by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
        captured_vars = hir_func.captured_vars
        for index, source in enumerate(capture_sources):
            source_var = source if isinstance(source, MirVar) else None
            captured_decl = captured_vars[index] if index < len(captured_vars) else None
            storage_abi = (
                source_var.callable_storage_abi if source_var is not None else None
            )
            if captured_decl is not None and id(captured_decl) in by_ref_ids:
                storage_abi = self._closure_by_ref_capture_storage_abi(
                    source_var, storage_abi
                )
            projected = (
                container_lifecycle_callable_metadata(storage_abi)
                if storage_abi is not None
                else None
            )
            callable_abis.append(
                projected.callable_abi
                if projected is not None and projected.callable_abi is not None
                else source_var.callable_abi
                if source_var is not None
                else None
            )
            tuple_elem_callable_abis.append(
                projected.tuple_elem_callable_abis
                if projected is not None
                and projected.tuple_elem_callable_abis is not None
                else source_var.tuple_elem_callable_abis
                if source_var is not None
                else None
            )
            tuple_elem_list_elem_callable_abis.append(
                projected.tuple_elem_list_elem_callable_abis
                if projected is not None
                and projected.tuple_elem_list_elem_callable_abis is not None
                else source_var.tuple_elem_list_elem_callable_abis
                if source_var is not None
                else None
            )
            tuple_elem_tuple_elem_callable_abis.append(
                projected.tuple_elem_tuple_elem_callable_abis
                if projected is not None
                and projected.tuple_elem_tuple_elem_callable_abis is not None
                else source_var.tuple_elem_tuple_elem_callable_abis
                if source_var is not None
                else None
            )
            tuple_elem_dict_value_callable_abis.append(
                projected.tuple_elem_dict_value_callable_abis
                if projected is not None
                and projected.tuple_elem_dict_value_callable_abis is not None
                else source_var.tuple_elem_dict_value_callable_abis
                if source_var is not None
                else None
            )
            callable_storage_abis.append(storage_abi)
        return ClosureCaptureMetadata(
            callable_abis=tuple(callable_abis),
            tuple_elem_callable_abis=tuple(tuple_elem_callable_abis),
            tuple_elem_list_elem_callable_abis=tuple(
                tuple_elem_list_elem_callable_abis
            ),
            tuple_elem_tuple_elem_callable_abis=tuple(
                tuple_elem_tuple_elem_callable_abis
            ),
            tuple_elem_dict_value_callable_abis=tuple(
                tuple_elem_dict_value_callable_abis
            ),
            callable_storage_abis=tuple(callable_storage_abis),
        )

    def _closure_by_ref_capture_storage_abi(
        self: CallCodegenHost,
        source_var: MirVar | None,
        source_storage_abi: CallableStorageAbi | None,
    ) -> CallableStorageAbi | None:
        """Wrap the inner ABI of a by-reference capture as a ref ABI."""

        if source_storage_abi is not None and source_storage_abi.kind == "ref":
            return source_storage_abi
        inner_storage_abi = (
            source_var.ref_inner_callable_storage_abi
            if source_var is not None
            else None
        )
        if inner_storage_abi is None:
            return None
        return CallableStorageAbi.ref(inner_storage_abi)

    def _closure_capture_callable_abi(
        self: CallCodegenHost,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> str | None:
        abis = metadata.callable_abis
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_callable_abis(
        self: CallCodegenHost,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> tuple[str | None, ...] | None:
        abis = metadata.tuple_elem_callable_abis
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_list_elem_callable_abis(
        self: CallCodegenHost,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> tuple[str | None, ...] | None:
        abis = metadata.tuple_elem_list_elem_callable_abis
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_tuple_elem_callable_abis(
        self: CallCodegenHost,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        abis = metadata.tuple_elem_tuple_elem_callable_abis
        return abis[index] if index < len(abis) else None

    def _closure_capture_tuple_elem_dict_value_callable_abis(
        self: CallCodegenHost,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> tuple[str | None, ...] | None:
        abis = metadata.tuple_elem_dict_value_callable_abis
        return abis[index] if index < len(abis) else None

    def _closure_capture_callable_storage_abi(
        self: CallCodegenHost,
        metadata: ClosureCaptureMetadata,
        index: int,
    ) -> CallableStorageAbi | None:
        abis = metadata.callable_storage_abis
        return abis[index] if index < len(abis) else None

    def _closure_capture_lifecycle_suffix(
        self: CallCodegenHost,
        hir_func: HirFunction,
        capture_types: list[object],
        metadata: ClosureCaptureMetadata,
    ) -> str:
        """Generate a stable lifecycle symbol suffix for a capture layout and recursive ABI."""

        captured_vars = tuple(hir_func.captured_vars)
        if len(captured_vars) != len(capture_types):
            raise ValueError("closure capture HIR types and LLVM layouts diverged")
        by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
        storage_abis = tuple(
            abi.describe() if abi is not None else None
            for abi in metadata.callable_storage_abis
        )
        key = (
            tuple(
                storage_abi_type_key(resolved_capture_type(captured)).stable_text()
                for captured in captured_vars
            ),
            tuple(id(captured) in by_ref_ids for captured in captured_vars),
            storage_abis,
            metadata.callable_abis,
            metadata.tuple_elem_callable_abis,
            metadata.tuple_elem_list_elem_callable_abis,
            metadata.tuple_elem_tuple_elem_callable_abis,
            metadata.tuple_elem_dict_value_callable_abis,
        )
        return f"_{abi_identity_hash(repr(key)):016x}"

    def _closure_capture_types(
        self: CallCodegenHost,
        hir_func: HirFunction | None,
        metadata: ClosureCaptureMetadata,
    ) -> list[object]:
        """Compute environment fields from HIR captures and explicit recursive ABIs."""

        if hir_func is None:
            return []
        types: list[object] = []
        by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
        for index, captured in enumerate(hir_func.captured_vars):
            captured_type = resolved_capture_type(captured)
            storage_abi = self._closure_capture_callable_storage_abi(metadata, index)
            if id(captured) in by_ref_ids:
                ref_type = HirRefType(inner=captured_type)
                types.append(
                    self._llvm_type_for_callable_storage_abi(
                        ref_type,
                        storage_abi
                        if storage_abi is not None and storage_abi.kind == "ref"
                        else None,
                    )
                )
            elif isinstance(captured_type, HirFuncType) and (
                self._closure_capture_callable_abi(metadata, index) == "clean"
                or (storage_abi is not None and storage_abi.kind == "callable")
            ):
                types.append(self._llvm_clean_callable_type(captured_type))
            elif isinstance(captured_type, HirTupleType):
                elem_abis = self._closure_capture_tuple_elem_callable_abis(
                    metadata, index
                )
                if elem_abis is not None or (
                    storage_abi is not None and storage_abi.kind == "tuple"
                ):
                    types.append(
                        self._llvm_tuple_type_for_abi(
                            captured_type,
                            callable_storage_abi=storage_abi
                            if storage_abi is not None and storage_abi.kind == "tuple"
                            else None,
                            elem_callable_abis=elem_abis,
                            elem_tuple_elem_callable_abis=(
                                self._closure_capture_tuple_elem_tuple_elem_callable_abis(
                                    metadata,
                                    index,
                                )
                            ),
                        )
                    )
                else:
                    types.append(self._llvm_type(captured_type))
            elif is_variant_family_type(captured_type):
                types.append(
                    self._llvm_variant_type(
                        captured_type,
                        callable_storage_abi=storage_abi
                        if storage_abi is not None and storage_abi.kind == "variant"
                        else None,
                    )
                )
            else:
                types.append(self._llvm_type(captured_type))
        return types
