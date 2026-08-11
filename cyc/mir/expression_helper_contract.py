"""定义 expression helper 共享的 callable storage metadata。"""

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
    """描述一个 storage 节点的递归 callable ABI 投影。"""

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
    """把递归 ABI 适配为当前 MIR lowering 消费的固定 payload。

    Args:
        abi: 权威递归 callable storage ABI。

    Returns:
        类型化的兼容字段投影。
    """

    projected = project_callable_storage_fields_for_abi(abi)
    return cast(CallableStorageMetadata, cast(object, projected))
