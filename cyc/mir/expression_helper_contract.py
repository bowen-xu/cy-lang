"""Define callable storage metadata shared across expression helpers."""

from __future__ import annotations

from typing import TypedDict, cast

from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)

__all__: list[str] = [
    "CallableStorageMetadata",
    "NestedCallableAbis",
    "OptionalCallableAbis",
    "callable_storage_metadata_for_abi",
]


OptionalCallableAbis = tuple[str | None, ...]
NestedCallableAbis = tuple[OptionalCallableAbis | None, ...]


class CallableStorageMetadata(TypedDict, total=False):
    """Describe the recursive callable ABI projection of a storage node."""

    callable_storage_abi: CallableStorageAbi | None
    callable_abi: str | None
    legacy_callable_boundary: bool
    elem_callable_abi: str | None
    elem_list_elem_callable_abi: str | None
    elem_tuple_elem_callable_abis: OptionalCallableAbis | None
    elem_tuple_elem_list_elem_callable_abis: OptionalCallableAbis | None
    elem_tuple_elem_tuple_elem_callable_abis: NestedCallableAbis | None
    elem_tuple_elem_dict_value_callable_abis: OptionalCallableAbis | None
    elem_dict_value_callable_abi: str | None
    elem_dict_value_list_elem_callable_abi: str | None
    elem_dict_value_tuple_elem_callable_abis: OptionalCallableAbis | None
    elem_dict_value_tuple_elem_list_elem_callable_abis: OptionalCallableAbis | None
    elem_dict_value_tuple_elem_tuple_elem_callable_abis: NestedCallableAbis | None
    elem_dict_value_tuple_elem_dict_value_callable_abis: OptionalCallableAbis | None
    elem_ref_inner_callable_abi: str | None
    value_callable_abi: str | None
    value_list_elem_callable_abi: str | None
    value_tuple_elem_callable_abis: OptionalCallableAbis | None
    value_tuple_elem_list_elem_callable_abis: OptionalCallableAbis | None
    value_tuple_elem_tuple_elem_callable_abis: NestedCallableAbis | None
    value_tuple_elem_dict_value_callable_abis: OptionalCallableAbis | None
    value_ref_inner_callable_abi: str | None
    tuple_elem_callable_abis: OptionalCallableAbis | None
    tuple_elem_list_elem_callable_abis: OptionalCallableAbis | None
    tuple_elem_tuple_elem_callable_abis: NestedCallableAbis | None
    tuple_elem_dict_value_callable_abis: OptionalCallableAbis | None
    tuple_elem_ref_inner_callable_abis: OptionalCallableAbis | None
    ref_inner_callable_abi: str | None
    ref_inner_tuple_elem_callable_abis: OptionalCallableAbis | None
    ref_inner_tuple_elem_list_elem_callable_abis: OptionalCallableAbis | None
    ref_inner_tuple_elem_tuple_elem_callable_abis: NestedCallableAbis | None
    ref_inner_tuple_elem_dict_value_callable_abis: OptionalCallableAbis | None


def callable_storage_metadata_for_abi(
    abi: CallableStorageAbi | None,
) -> CallableStorageMetadata:
    """Adapt a recursive ABI into the fixed payload consumed by current MIR lowering.

    Args:
        abi: Authoritative recursive callable storage ABI.

    Returns:
        Typed compatibility field projection.
    """

    projected = project_callable_storage_fields_for_abi(abi)
    return cast(CallableStorageMetadata, cast(object, projected))
