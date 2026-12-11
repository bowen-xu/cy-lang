"""Provide pure projections and child lookups for recursive callable storage ABI."""

from __future__ import annotations

from typing import cast

from cyc.hir.nodes import HirArrayType
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
    project_callable_storage_fields_for_abi,
)

__all__: list[str] = [
    "array_element_callable_storage_abi",
    "child_callable_storage_abi",
    "dict_value_callable_storage_abi",
    "list_element_callable_storage_abi",
    "projected_dict_value_fields",
    "projected_list_element_fields",
    "projected_set_element_fields",
    "ref_inner_callable_storage_abi",
    "set_element_callable_storage_abi",
    "variant_member_callable_storage_abi",
    "variant_member_callable_storage_abis",
    "with_projected_callable_storage_fields",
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
    """Normalize a metadata or ABI node into a recursive callable ABI."""

    if isinstance(source, dict):
        return _storage_abi(source)
    return source


def with_projected_callable_storage_fields(
    metadata: _CallableStorageMetadata,
) -> _CallableStorageMetadata:
    """Fill fixed-depth fields consumed by current codegen using recursive ABI.

    Fields expressible by recursive metadata take precedence; paths that cannot
    yet be projected retain the legacy fields passed by the caller.
    """

    abi = _storage_abi(metadata)
    if abi is None:
        return metadata
    expanded = dict(metadata)
    for key, value in project_callable_storage_fields_for_abi(abi).items():
        if value is not None:
            expanded[key] = value
    return expanded


def projected_list_element_fields(
    element_storage_abi: CallableStorageAbi | None,
) -> _CallableStorageMetadata:
    """Return compatibility projection fields for the list element ABI."""

    if element_storage_abi is None:
        return {}
    return with_projected_callable_storage_fields(
        {"callable_storage_abi": CallableStorageAbi.list(element_storage_abi)}
    )


def projected_dict_value_fields(
    value_storage_abi: CallableStorageAbi | None,
) -> _CallableStorageMetadata:
    """Return compatibility projection fields for the dict value ABI."""

    if value_storage_abi is None:
        return {}
    return with_projected_callable_storage_fields(
        {"callable_storage_abi": CallableStorageAbi.dict_value(value_storage_abi)}
    )


def projected_set_element_fields(
    element_storage_abi: CallableStorageAbi | None,
) -> _CallableStorageMetadata:
    """Return compatibility projection fields for the set element ABI."""

    if element_storage_abi is None:
        return {}
    return with_projected_callable_storage_fields(
        {"callable_storage_abi": CallableStorageAbi.set(element_storage_abi)}
    )


def list_element_callable_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """Return the element callable ABI for list storage."""

    return child_callable_storage_abi(_source_storage_abi(source), "list")


def dict_value_callable_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """Return the value callable ABI for dict storage."""

    return child_callable_storage_abi(_source_storage_abi(source), "dict_value")


def set_element_callable_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """Return the element callable ABI for set storage."""

    return child_callable_storage_abi(_source_storage_abi(source), "set")


def ref_inner_callable_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """Return the inner callable ABI for ref storage."""

    return child_callable_storage_abi(_source_storage_abi(source), "ref")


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
) -> CallableStorageAbi | None:
    """Return the element callable ABI for array storage."""

    resolved_abi = array_storage_abi or clean_callable_storage_abi_for_type(array_type)
    return child_callable_storage_abi(resolved_abi, "array")
