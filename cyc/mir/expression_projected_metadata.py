"""Callable metadata projection and application for expression helpers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from cyc.hir.nodes import (
    HirCrefType,
    HirFuncType,
    HirListType,
    HirPtrType,
    HirRefType,
    HirSetType,
    HirTupleType,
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


def _indexed[ValueT](values: tuple[ValueT, ...] | None, index: int) -> ValueT | None:
    """Safely read the specified element from tuple metadata."""

    if values is None or index < 0 or index >= len(values):
        return None
    return values[index]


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
        projected = callable_storage_metadata_for_abi(child_abi)
        callable_abi = (
            None
            if tuple_var is None
            else _indexed(tuple_var.tuple_elem_callable_abis, index)
        )
        list_elem_abi = (
            None
            if tuple_var is None
            else _indexed(tuple_var.tuple_elem_list_elem_callable_abis, index)
        )
        tuple_elem_abis = (
            None
            if tuple_var is None
            else _indexed(tuple_var.tuple_elem_tuple_elem_callable_abis, index)
        )
        dict_value_abi = (
            None
            if tuple_var is None
            else _indexed(tuple_var.tuple_elem_dict_value_callable_abis, index)
        )
        ref_inner_abi = (
            None
            if tuple_var is None
            else _indexed(tuple_var.tuple_elem_ref_inner_callable_abis, index)
        )
        metadata = CallableStorageMetadata(
            callable_abi=projected.get("callable_abi") or callable_abi,
            elem_list_elem_callable_abi=(
                projected.get("elem_list_elem_callable_abi") or list_elem_abi
            ),
            elem_tuple_elem_callable_abis=(
                projected.get("elem_tuple_elem_callable_abis") or tuple_elem_abis
            ),
            value_callable_abi=projected.get("value_callable_abi") or dict_value_abi,
            ref_inner_callable_abi=(
                projected.get("ref_inner_callable_abi") or ref_inner_abi
            ),
        )
        metadata["callable_storage_abi"] = child_abi
        metadata.update(projected)
        elem_callable_abi = metadata.get("elem_callable_abi")
        if (
            child_abi is not None
            and child_abi.kind == "list"
            and elem_callable_abi is not None
        ):
            if metadata.get("elem_list_elem_callable_abi") is None:
                metadata["elem_list_elem_callable_abi"] = elem_callable_abi
            metadata["elem_callable_abi"] = None
        return metadata

    def _apply_projected_ref_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: CallableStorageMetadata,
    ) -> None:
        """Apply ref/cref target and its tuple-inner callable metadata."""

        host = cast(ExpressionHelperHost, cast(object, self))

        ref_inner_callable_abi = (
            metadata.get("ref_inner_callable_abi")
            or metadata.get("elem_ref_inner_callable_abi")
            or metadata.get("value_ref_inner_callable_abi")
        )
        canonical_target_type = host._canonical_type(target_type)
        if (
            isinstance(canonical_target_type, (HirRefType, HirCrefType))
            and isinstance(host._canonical_type(canonical_target_type.inner), HirFuncType)
            and ref_inner_callable_abi is not None
        ):
            target.ref_inner_callable_abi = ref_inner_callable_abi
        if isinstance(canonical_target_type, (HirRefType, HirCrefType)) and isinstance(
            host._canonical_type(canonical_target_type.inner), HirTupleType
        ):
            if metadata.get("ref_inner_tuple_elem_callable_abis") is not None:
                target.ref_inner_tuple_elem_callable_abis = metadata.get(
                    "ref_inner_tuple_elem_callable_abis"
                )
            if metadata.get("ref_inner_tuple_elem_list_elem_callable_abis") is not None:
                target.ref_inner_tuple_elem_list_elem_callable_abis = metadata.get(
                    "ref_inner_tuple_elem_list_elem_callable_abis"
                )
            if metadata.get("ref_inner_tuple_elem_tuple_elem_callable_abis") is not None:
                target.ref_inner_tuple_elem_tuple_elem_callable_abis = metadata.get(
                    "ref_inner_tuple_elem_tuple_elem_callable_abis"
                )
            if metadata.get("ref_inner_tuple_elem_dict_value_callable_abis") is not None:
                target.ref_inner_tuple_elem_dict_value_callable_abis = metadata.get(
                    "ref_inner_tuple_elem_dict_value_callable_abis"
                )
        target_storage_abi = target.callable_storage_abi
        if (
            isinstance(canonical_target_type, (HirRefType, HirCrefType))
            and target_storage_abi is not None
            and target_storage_abi.kind == "ref"
        ):
            inner_storage_abi = host._ref_inner_callable_storage_abi(
                None, target_storage_abi
            )
            if inner_storage_abi is not None:
                target.ref_inner_callable_storage_abi = inner_storage_abi

    def _apply_projected_collection_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: CallableStorageMetadata,
    ) -> None:
        """Apply recursive callable metadata for list/dict/set."""

        host = cast(ExpressionHelperHost, cast(object, self))

        elem_callable_abi = metadata.get("elem_callable_abi")
        canonical_target_type = host._canonical_type(target_type)
        if isinstance(canonical_target_type, HirSetType):
            elem_callable_abi = None
        elem_list_elem_callable_abi = metadata.get("elem_list_elem_callable_abi")
        if (
            isinstance(canonical_target_type, HirListType)
            and isinstance(host._canonical_type(canonical_target_type.inner), HirFuncType)
            and elem_callable_abi is not None
            and elem_list_elem_callable_abi is None
        ):
            elem_list_elem_callable_abi = elem_callable_abi
            elem_callable_abi = None
        elem_keys = (
            "elem_callable_abi",
            "elem_list_elem_callable_abi",
            "elem_tuple_elem_callable_abis",
            "elem_tuple_elem_list_elem_callable_abis",
            "elem_tuple_elem_tuple_elem_callable_abis",
            "elem_tuple_elem_dict_value_callable_abis",
            "elem_dict_value_callable_abi",
            "elem_dict_value_list_elem_callable_abi",
            "elem_dict_value_tuple_elem_callable_abis",
            "elem_dict_value_tuple_elem_list_elem_callable_abis",
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis",
            "elem_dict_value_tuple_elem_dict_value_callable_abis",
            "elem_ref_inner_callable_abi",
        )
        if any(metadata.get(key) is not None for key in elem_keys):
            host._apply_list_element_callable_metadata(
                target,
                target_type,
                elem_callable_abi=elem_callable_abi,
                elem_list_elem_callable_abi=elem_list_elem_callable_abi,
                elem_tuple_elem_callable_abis=metadata.get(
                    "elem_tuple_elem_callable_abis"
                ),
                elem_tuple_elem_list_elem_callable_abis=metadata.get(
                    "elem_tuple_elem_list_elem_callable_abis"
                ),
                elem_tuple_elem_tuple_elem_callable_abis=metadata.get(
                    "elem_tuple_elem_tuple_elem_callable_abis"
                ),
                elem_tuple_elem_dict_value_callable_abis=metadata.get(
                    "elem_tuple_elem_dict_value_callable_abis"
                ),
                elem_dict_value_callable_abi=metadata.get(
                    "elem_dict_value_callable_abi"
                ),
                elem_dict_value_list_elem_callable_abi=metadata.get(
                    "elem_dict_value_list_elem_callable_abi"
                ),
                elem_dict_value_tuple_elem_callable_abis=metadata.get(
                    "elem_dict_value_tuple_elem_callable_abis"
                ),
                elem_dict_value_tuple_elem_list_elem_callable_abis=metadata.get(
                    "elem_dict_value_tuple_elem_list_elem_callable_abis"
                ),
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=metadata.get(
                    "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
                ),
                elem_dict_value_tuple_elem_dict_value_callable_abis=metadata.get(
                    "elem_dict_value_tuple_elem_dict_value_callable_abis"
                ),
                elem_ref_inner_callable_abi=metadata.get("elem_ref_inner_callable_abi"),
            )
        value_keys = (
            "value_callable_abi",
            "value_list_elem_callable_abi",
            "value_tuple_elem_callable_abis",
            "value_tuple_elem_list_elem_callable_abis",
            "value_tuple_elem_tuple_elem_callable_abis",
            "value_tuple_elem_dict_value_callable_abis",
            "value_ref_inner_callable_abi",
        )
        if any(metadata.get(key) is not None for key in value_keys):
            host._apply_dict_value_callable_metadata(
                target,
                target_type,
                value_callable_abi=metadata.get("value_callable_abi"),
                value_list_elem_callable_abi=metadata.get(
                    "value_list_elem_callable_abi"
                ),
                value_tuple_elem_callable_abis=metadata.get(
                    "value_tuple_elem_callable_abis"
                ),
                value_tuple_elem_list_elem_callable_abis=metadata.get(
                    "value_tuple_elem_list_elem_callable_abis"
                ),
                value_tuple_elem_tuple_elem_callable_abis=metadata.get(
                    "value_tuple_elem_tuple_elem_callable_abis"
                ),
                value_tuple_elem_dict_value_callable_abis=metadata.get(
                    "value_tuple_elem_dict_value_callable_abis"
                ),
                value_ref_inner_callable_abi=metadata.get("value_ref_inner_callable_abi"),
            )
        if (
            isinstance(canonical_target_type, HirSetType)
            and metadata.get("elem_callable_abi") is not None
        ):
            target.set_elem_callable_abi = metadata.get("elem_callable_abi")

    def _apply_projected_tuple_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: CallableStorageMetadata,
    ) -> None:
        """Apply tuple element callable metadata."""

        host = cast(ExpressionHelperHost, cast(object, self))

        if not isinstance(host._canonical_type(target_type), HirTupleType):
            return
        if metadata.get("tuple_elem_callable_abis") is not None:
            target.tuple_elem_callable_abis = metadata.get("tuple_elem_callable_abis")
        if metadata.get("tuple_elem_list_elem_callable_abis") is not None:
            target.tuple_elem_list_elem_callable_abis = metadata.get(
                "tuple_elem_list_elem_callable_abis"
            )
        if metadata.get("tuple_elem_tuple_elem_callable_abis") is not None:
            target.tuple_elem_tuple_elem_callable_abis = metadata.get(
                "tuple_elem_tuple_elem_callable_abis"
            )
        if metadata.get("tuple_elem_dict_value_callable_abis") is not None:
            target.tuple_elem_dict_value_callable_abis = metadata.get(
                "tuple_elem_dict_value_callable_abis"
            )
        if metadata.get("tuple_elem_ref_inner_callable_abis") is not None:
            target.tuple_elem_ref_inner_callable_abis = metadata.get(
                "tuple_elem_ref_inner_callable_abis"
            )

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
        host._apply_projected_collection_callable_storage_metadata(
            target, target_type, typed_metadata
        )
        host._apply_projected_tuple_callable_storage_metadata(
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
        field_storage_abi = host._class_field_clean_callable_storage_abi(
            class_name, field_name, field_type
        )
        metadata = callable_storage_metadata_for_abi(field_storage_abi)
        if host._class_field_uses_clean_callable_storage(
            class_name, field_name, field_type
        ):
            _ = metadata.setdefault("callable_abi", "clean")
        tuple_abis = host._class_field_clean_callable_tuple_abis(
            class_name, field_name, field_type
        )
        if tuple_abis is not None:
            _ = metadata.setdefault("tuple_elem_callable_abis", tuple_abis)
        list_elem_callable_abi = host._class_field_clean_callable_list_elem_abi(
            class_name, field_name, field_type
        )
        if list_elem_callable_abi is not None:
            _ = metadata.setdefault("elem_callable_abi", list_elem_callable_abi)
        list_list_elem_callable_abi = (
            host._class_field_clean_callable_list_list_elem_abi(
                class_name,
                field_name,
                field_type,
            )
        )
        if list_list_elem_callable_abi is not None:
            _ = metadata.setdefault(
                "elem_list_elem_callable_abi", list_list_elem_callable_abi
            )
        list_tuple_abis = host._class_field_clean_callable_list_tuple_abis(
            class_name, field_name, field_type
        )
        if list_tuple_abis is not None:
            _ = metadata.setdefault("elem_tuple_elem_callable_abis", list_tuple_abis)
        list_tuple_list_abis = (
            host._list_elem_tuple_list_elem_callable_abis_for_clean_signature(
                field_type
            )
        )
        if list_tuple_list_abis is not None:
            _ = metadata.setdefault(
                "elem_tuple_elem_list_elem_callable_abis", list_tuple_list_abis
            )
        list_tuple_tuple_abis = (
            host._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
                field_type
            )
        )
        if list_tuple_tuple_abis is not None:
            _ = metadata.setdefault(
                "elem_tuple_elem_tuple_elem_callable_abis", list_tuple_tuple_abis
            )
        list_tuple_dict_abis = (
            host._list_elem_tuple_dict_value_callable_abis_for_clean_signature(
                field_type
            )
        )
        if list_tuple_dict_abis is not None:
            _ = metadata.setdefault(
                "elem_tuple_elem_dict_value_callable_abis", list_tuple_dict_abis
            )
        dict_value_callable_abi = host._class_field_clean_callable_dict_value_abi(
            class_name, field_name, field_type
        )
        if dict_value_callable_abi is not None:
            _ = metadata.setdefault("value_callable_abi", dict_value_callable_abi)
        dict_value_list_elem_callable_abi = (
            host._class_field_clean_callable_dict_list_elem_abi(
                class_name,
                field_name,
                field_type,
            )
        )
        if dict_value_list_elem_callable_abi is not None:
            _ = metadata.setdefault(
                "value_list_elem_callable_abi", dict_value_list_elem_callable_abi
            )
        dict_tuple_abis = host._class_field_clean_callable_dict_tuple_abis(
            class_name, field_name, field_type
        )
        if dict_tuple_abis is not None:
            _ = metadata.setdefault("value_tuple_elem_callable_abis", dict_tuple_abis)
        dict_tuple_list_abis = (
            host._dict_value_tuple_list_elem_callable_abis_for_clean_signature(
                field_type
            )
        )
        if dict_tuple_list_abis is not None:
            _ = metadata.setdefault(
                "value_tuple_elem_list_elem_callable_abis", dict_tuple_list_abis
            )
        dict_tuple_tuple_abis = (
            host._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
                field_type
            )
        )
        if dict_tuple_tuple_abis is not None:
            _ = metadata.setdefault(
                "value_tuple_elem_tuple_elem_callable_abis", dict_tuple_tuple_abis
            )
        dict_tuple_dict_abis = (
            host._dict_value_tuple_dict_value_callable_abis_for_clean_signature(
                field_type
            )
        )
        if dict_tuple_dict_abis is not None:
            _ = metadata.setdefault(
                "value_tuple_elem_dict_value_callable_abis", dict_tuple_dict_abis
            )
        target_storage_abi = (
            field_storage_abi
            or host._callable_storage_abi_for_clean_signature(field_type)
        )
        if not metadata and target_storage_abi is None:
            return
        if target_storage_abi is not None:
            _ = metadata.setdefault("callable_storage_abi", target_storage_abi)
        if metadata:
            host._apply_projected_callable_storage_metadata(
                target, field_type, metadata
            )
