"""提供 recursive callable storage ABI 的纯投影与 child lookup。"""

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
    """读取已经由 MIR lowering 验证的 recursive callable ABI。"""

    return cast(CallableStorageAbi | None, metadata.get(key))


def _source_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """把 metadata 或 ABI 节点统一为 recursive callable ABI。"""

    if isinstance(source, dict):
        return _storage_abi(source)
    return source


def with_projected_callable_storage_fields(
    metadata: _CallableStorageMetadata,
) -> _CallableStorageMetadata:
    """用 recursive ABI 补齐当前 codegen 消费的固定深度字段。

    recursive metadata 能表达的字段优先；尚不能投影的路径继续保留调用方传入的
    legacy 字段。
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
    """返回 list element ABI 对应的兼容投影字段。"""

    if element_storage_abi is None:
        return {}
    return with_projected_callable_storage_fields(
        {"callable_storage_abi": CallableStorageAbi.list(element_storage_abi)}
    )


def projected_dict_value_fields(
    value_storage_abi: CallableStorageAbi | None,
) -> _CallableStorageMetadata:
    """返回 dict value ABI 对应的兼容投影字段。"""

    if value_storage_abi is None:
        return {}
    return with_projected_callable_storage_fields(
        {"callable_storage_abi": CallableStorageAbi.dict_value(value_storage_abi)}
    )


def projected_set_element_fields(
    element_storage_abi: CallableStorageAbi | None,
) -> _CallableStorageMetadata:
    """返回 set element ABI 对应的兼容投影字段。"""

    if element_storage_abi is None:
        return {}
    return with_projected_callable_storage_fields(
        {"callable_storage_abi": CallableStorageAbi.set(element_storage_abi)}
    )


def list_element_callable_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """返回 list storage 的 element callable ABI。"""

    return child_callable_storage_abi(_source_storage_abi(source), "list")


def dict_value_callable_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """返回 dict storage 的 value callable ABI。"""

    return child_callable_storage_abi(_source_storage_abi(source), "dict_value")


def set_element_callable_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """返回 set storage 的 element callable ABI。"""

    return child_callable_storage_abi(_source_storage_abi(source), "set")


def ref_inner_callable_storage_abi(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """返回 ref storage 的 inner callable ABI。"""

    return child_callable_storage_abi(_source_storage_abi(source), "ref")


def variant_member_callable_storage_abi(
    member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None,
    index: int,
) -> CallableStorageAbi | None:
    """返回指定 variant member 的 callable storage ABI。"""

    if member_callable_storage_abis is None or index >= len(
        member_callable_storage_abis
    ):
        return None
    return member_callable_storage_abis[index]


def variant_member_callable_storage_abis(
    source: _CallableStorageMetadata | CallableStorageAbi | None,
) -> tuple[CallableStorageAbi | None, ...] | None:
    """返回 variant storage 的全部 member callable ABI。"""

    abi = _source_storage_abi(source)
    if abi is None or abi.kind != "variant":
        return None
    return abi.children_for("variant")


def child_callable_storage_abi(
    abi: CallableStorageAbi | None,
    expected_kind: str,
) -> CallableStorageAbi | None:
    """仅在 storage kind 匹配时返回其唯一 child ABI。"""

    if abi is None:
        return None
    return abi.child(expected_kind)


def array_element_callable_storage_abi(
    array_type: HirArrayType | None,
    array_storage_abi: CallableStorageAbi | None = None,
) -> CallableStorageAbi | None:
    """返回 array storage 的 element callable ABI。"""

    resolved_abi = array_storage_abi or clean_callable_storage_abi_for_type(array_type)
    return child_callable_storage_abi(resolved_abi, "array")
