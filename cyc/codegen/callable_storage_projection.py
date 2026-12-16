"""Provide pure child lookups for recursive callable storage ABI."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from cyc.hir.nodes import HirArrayType, HirClass
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
)

__all__: list[str] = [
    "array_element_callable_storage_abi",
    "child_callable_storage_abi",
    "field_callable_storage_abi",
    "ref_inner_callable_storage_abi",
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


def _source_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """Normalize a metadata mapping or ABI node into a recursive callable ABI."""

    if isinstance(source, dict):
        return _storage_abi(source)
    return source


def ref_inner_callable_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """Return the inner callable ABI for ``ref``/``cref``/``ptr`` storage."""

    return child_callable_storage_abi(_source_storage_abi(source), "ref")


def field_callable_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
    field_name: str,
) -> CallableStorageAbi | None:
    """Return the callable storage ABI for a named class/struct field."""

    abi = _source_storage_abi(source)
    if abi is None:
        return None
    return abi.field(field_name)


def tuple_element_callable_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
    index: int,
) -> CallableStorageAbi | None:
    """Return the callable storage ABI for a positional tuple element."""

    abi = _source_storage_abi(source)
    if abi is None:
        return None
    return abi.child_at("tuple", index)


def variant_member_callable_storage_abi(
    member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None,
    index: int,
) -> CallableStorageAbi | None:
    """Return the callable storage ABI for the specified variant member."""

    if member_callable_storage_abis is None or index >= len(
        member_callable_storage_abis
    ):
        return None
    return member_callable_storage_abis[index]


def variant_member_callable_storage_abis(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> tuple[CallableStorageAbi | None, ...] | None:
    """Return all member callable ABIs for variant storage."""

    abi = _source_storage_abi(source)
    if abi is None or abi.kind != "variant":
        return None
    return abi.children_for("variant")


def child_callable_storage_abi(
    abi: CallableStorageAbi | None,
    expected_kind: str,
) -> CallableStorageAbi | None:
    """Return the unique child ABI only when the storage kind matches."""

    if abi is None:
        return None
    return abi.child(expected_kind)


def array_element_callable_storage_abi(
    array_type: HirArrayType | None,
    array_storage_abi: CallableStorageAbi | None = None,
    *,
    classes: Mapping[str, HirClass] | None = None,
) -> CallableStorageAbi | None:
    """Return the element callable ABI for array storage."""

    resolved_abi = array_storage_abi or clean_callable_storage_abi_for_type(
        array_type,
        classes=classes,
    )
    return child_callable_storage_abi(resolved_abi, "array")
