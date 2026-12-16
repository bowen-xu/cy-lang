"""Bind recursive callable storage ABI metadata at the codegen boundary."""

from __future__ import annotations

from typing import cast

from cyc.codegen.callable_storage_projection import (
    array_element_callable_storage_abi,
    child_callable_storage_abi,
    field_callable_storage_abi,
    ref_inner_callable_storage_abi,
    tuple_element_callable_storage_abi,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
)
from cyc.hir.nodes import (
    HirCrefType,
    HirFuncType,
    HirPtrType,
    HirRefType,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = [
    "array_element_callable_storage_abi",
    "bind_storage_value_metadata_from_meta",
    "bind_tuple_metadata_from_meta",
    "child_callable_storage_abi",
    "field_callable_storage_abi",
    "ref_inner_callable_storage_abi",
    "tuple_child_callable_storage_metadata",
    "tuple_element_callable_storage_abi",
    "variant_member_callable_storage_abi",
    "variant_member_callable_storage_abis",
]

type _CallableStorageMetadata = dict[str, object]


def _storage_abi(
    metadata: _CallableStorageMetadata,
    key: str = "callable_storage_abi",
) -> CallableStorageAbi | None:
    """Read the recursive callable ABI already validated by MIR lowering."""

    return cast(CallableStorageAbi | None, metadata.get(key))


def _text(metadata: _CallableStorageMetadata, key: str) -> str | None:
    """Read an optional direct callable ABI tag."""

    return cast(str | None, metadata.get(key))


def tuple_child_callable_storage_metadata(
    index: int,
    *,
    callable_storage_abi: CallableStorageAbi | None = None,
) -> _CallableStorageMetadata:
    """Return cleanup/copy callable metadata for a tuple child."""

    child_abi = tuple_element_callable_storage_abi(callable_storage_abi, index)
    callable_abi = (
        "clean" if child_abi is not None and child_abi.kind == "callable" else None
    )
    ref_inner = ref_inner_callable_storage_abi(child_abi)
    ref_inner_callable_abi = (
        "clean" if ref_inner is not None and ref_inner.kind == "callable" else None
    )
    return {
        "callable_storage_abi": child_abi,
        "callable_abi": callable_abi,
        "ref_inner_callable_abi": ref_inner_callable_abi,
    }


def bind_tuple_metadata_from_meta(
    var: MirVar,
    metadata: _CallableStorageMetadata,
) -> None:
    """Bind tuple-level recursive callable storage metadata to a MIR variable."""

    var.callable_storage_abi = _storage_abi(metadata)


def bind_storage_value_metadata_from_meta(
    var: MirVar,
    value_type: HirType,
    metadata: _CallableStorageMetadata,
) -> None:
    """Bind recursive callable storage metadata by HIR storage type."""

    abi = _storage_abi(metadata)
    var.callable_storage_abi = abi
    if isinstance(value_type, HirFuncType):
        direct_abi = _text(metadata, "callable_abi")
        var.callable_abi = (
            "clean"
            if direct_abi == "clean" or (abi is not None and abi.kind == "callable")
            else direct_abi
        )
        return
    if isinstance(value_type, (HirPtrType, HirRefType, HirCrefType)):
        _bind_ref_inner_callable_metadata(
            var,
            value_type,
            _text(metadata, "ref_inner_callable_abi"),
            abi,
        )


def _bind_ref_inner_callable_metadata(
    var: MirVar,
    value_type: HirType | None,
    ref_inner_callable_abi: str | None,
    callable_storage_abi: CallableStorageAbi | None,
) -> None:
    """Bind inner callable storage ABI for ``ref``/``cref``/``ptr`` values."""

    if not isinstance(value_type, (HirPtrType, HirRefType, HirCrefType)):
        return
    child = ref_inner_callable_storage_abi(callable_storage_abi)
    if child is not None:
        var.ref_inner_callable_storage_abi = child
    if isinstance(value_type.inner, HirFuncType) and (
        ref_inner_callable_abi == "clean"
        or (child is not None and child.kind == "callable")
    ):
        var.ref_inner_callable_abi = "clean"
