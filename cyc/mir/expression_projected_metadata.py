"""Callable metadata projection and application for expression helpers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from cyc.hir.nodes import (
    HirCrefType,
    HirFuncType,
    HirPtrType,
    HirRefType,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_helper_contract import (
    CallableStorageMetadata,
    callable_storage_metadata_for_abi,
)
from cyc.mir.expression_helper_host import ExpressionHelperHost
from cyc.mir.ir import MirVar

__all__: list[str] = ["ExpressionProjectedMetadataMixin"]


class ExpressionProjectedMetadataMixin:
    """Encapsulate MIR helpers related to projected_metadata."""

    def _project_tuple_element_callable_metadata(
        self,
        tuple_var: MirVar | None,
        index: int,
        tuple_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageMetadata:
        host = cast(ExpressionHelperHost, cast(object, self))
        if tuple_callable_storage_abi is None and tuple_var is not None:
            storage_abi = tuple_var.callable_storage_abi
            if isinstance(storage_abi, CallableStorageAbi):
                tuple_callable_storage_abi = storage_abi
        child_abi = host._tuple_child_callable_storage_abi(
            tuple_callable_storage_abi, index
        )
        metadata = callable_storage_metadata_for_abi(child_abi)
        metadata["callable_storage_abi"] = child_abi
        return metadata

    def _apply_projected_ref_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: CallableStorageMetadata,
    ) -> None:
        """Apply ref/cref/ptr target inner callable metadata."""

        host = cast(ExpressionHelperHost, cast(object, self))
        canonical_target_type = host._canonical_type(target_type)
        if not isinstance(
            canonical_target_type, (HirRefType, HirCrefType, HirPtrType)
        ):
            return
        ref_inner_callable_abi = metadata.get("ref_inner_callable_abi")
        if (
            isinstance(host._canonical_type(canonical_target_type.inner), HirFuncType)
            and ref_inner_callable_abi is not None
        ):
            target.ref_inner_callable_abi = ref_inner_callable_abi
        ref_inner_storage_abi = metadata.get("ref_inner_callable_storage_abi")
        if isinstance(ref_inner_storage_abi, CallableStorageAbi):
            target.ref_inner_callable_storage_abi = ref_inner_storage_abi
            if (
                ref_inner_storage_abi.kind == "callable"
                and isinstance(
                    host._canonical_type(canonical_target_type.inner), HirFuncType
                )
            ):
                target.ref_inner_callable_abi = "clean"
            return
        target_storage_abi = target.callable_storage_abi
        if target_storage_abi is not None and target_storage_abi.kind == "ref":
            inner_storage_abi = host._ref_inner_callable_storage_abi(
                None, target_storage_abi
            )
            if inner_storage_abi is not None:
                target.ref_inner_callable_storage_abi = inner_storage_abi
                if (
                    inner_storage_abi.kind == "callable"
                    and isinstance(
                        host._canonical_type(canonical_target_type.inner), HirFuncType
                    )
                ):
                    target.ref_inner_callable_abi = "clean"

    def _apply_projected_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: Mapping[str, object],
    ) -> None:
        host = cast(ExpressionHelperHost, cast(object, self))
        typed_metadata = cast(CallableStorageMetadata, metadata)
        target_type = host._canonical_type(target_type)
        if (
            typed_metadata.get("callable_storage_abi") is not None
            and target.callable_storage_abi is None
        ):
            target.callable_storage_abi = typed_metadata.get("callable_storage_abi")
        if typed_metadata.get("callable_abi") is not None:
            target.callable_abi = typed_metadata.get("callable_abi")
        host._apply_projected_ref_callable_storage_metadata(
            target, target_type, typed_metadata
        )

    def _apply_class_field_callable_storage_metadata(
        self,
        target: MirVar,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> None:
        host = cast(ExpressionHelperHost, cast(object, self))
        canonical_field_type = host._canonical_type(field_type)
        if isinstance(canonical_field_type, HirPtrType):
            host._mark_ref_inner_clean_callable_storage_abi(
                target, canonical_field_type
            )
            return
        field_storage_abi = (
            host._class_field_clean_callable_storage_abi(
                class_name, field_name, field_type
            )
            or host._callable_storage_abi_for_clean_signature(field_type)
        )
        metadata = callable_storage_metadata_for_abi(field_storage_abi)
        if host._class_field_uses_clean_callable_storage(
            class_name, field_name, field_type
        ):
            _ = metadata.setdefault("callable_abi", "clean")
        if not metadata and field_storage_abi is None:
            return
        if field_storage_abi is not None:
            _ = metadata.setdefault("callable_storage_abi", field_storage_abi)
        if metadata:
            host._apply_projected_callable_storage_metadata(
                target, field_type, metadata
            )
