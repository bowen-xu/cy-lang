"""定义 container cleanup fragments 的强类型 metadata 契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypedDict, cast

from cyc.hir.nodes import HirType, HirUnresolvedType
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.cleanup_contract import CleanupContainerKind
from cyc.mir.ir import MirOperand, MirVar

__all__: list[str] = [
    "HEAP_ITERATOR_STORAGE_NAMES",
    "HEAP_ITERATOR_TYPE_NAMES",
    "ContainerCleanupCallableProjection",
    "ContainerCleanupIteratorType",
    "ContainerCleanupMetadata",
    "ContainerFreeKeywordArguments",
    "OwnedArrayDestructorMetadata",
    "container_child_callable_storage_abi",
    "container_cleanup_callable_projection",
    "container_free_keyword_arguments",
    "container_kind",
    "container_type",
    "is_heap_iterator_type",
    "iterator_type_layout",
    "mir_var_from_operand",
    "optional_container_cleanup_metadata",
    "required_cleanup_operand",
]

HEAP_ITERATOR_TYPE_NAMES: frozenset[str] = frozenset({
    "list.iterator",
    "dict.iterator",
    "set.iterator",
    "dict.values.iterator",
    "dict.items.iterator",
})
HEAP_ITERATOR_STORAGE_NAMES: frozenset[str] = frozenset(
    f"{name}.storage" for name in HEAP_ITERATOR_TYPE_NAMES
)


def is_heap_iterator_type(hir_type: HirType | None) -> bool:
    """判断类型是否为堆分配、带引用计数的保存迭代器。"""

    return isinstance(hir_type, HirUnresolvedType) and (
        hir_type.name in HEAP_ITERATOR_TYPE_NAMES
        or hir_type.name in HEAP_ITERATOR_STORAGE_NAMES
    )


_NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]


class ContainerCleanupMetadata(TypedDict, total=False):
    """描述 codegen 从 MIR cleanup payload 消费的固定字段。"""

    kind: CleanupContainerKind
    type: HirType
    may_unwind: bool
    active_unwind: bool
    callable_storage_abi: CallableStorageAbi
    elem_callable_abi: str
    elem_tuple_elem_callable_abis: tuple[str | None, ...]
    elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
    elem_list_elem_callable_abi: str
    elem_dict_value_callable_abi: str
    elem_dict_value_list_elem_callable_abi: str
    elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...]
    elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
    value_callable_abi: str
    value_list_elem_callable_abi: str
    value_tuple_elem_callable_abis: tuple[str | None, ...]
    value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]


class ContainerFreeKeywordArguments(TypedDict):
    """描述 ``_emit_container_free_value`` 的完整 keyword 参数。"""

    may_unwind: bool
    callable_storage_abi: CallableStorageAbi | None
    elem_callable_abi: str | None
    elem_tuple_elem_callable_abis: tuple[str | None, ...] | None
    elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None
    elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None
    elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None
    elem_list_elem_callable_abi: str | None
    elem_dict_value_callable_abi: str | None
    elem_dict_value_list_elem_callable_abi: str | None
    elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None
    elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None
    elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None
    elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None
    value_callable_abi: str | None
    value_list_elem_callable_abi: str | None
    value_tuple_elem_callable_abis: tuple[str | None, ...] | None
    value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None
    value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None
    value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None


class OwnedArrayDestructorMetadata(TypedDict):
    """描述 owned array destructor 传给 array layout emitter 的字段。"""

    array_type: HirType
    callable_storage_abi: CallableStorageAbi | None


class _ProjectedContainerCallableFields(TypedDict, total=False):
    """描述 recursive callable ABI 的现有固定深度投影。"""

    elem_callable_abi: str
    elem_list_elem_callable_abi: str
    elem_tuple_elem_callable_abis: tuple[str | None, ...]
    elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
    elem_dict_value_callable_abi: str
    elem_dict_value_list_elem_callable_abi: str
    elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...]
    elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
    value_callable_abi: str
    value_list_elem_callable_abi: str
    value_tuple_elem_callable_abis: tuple[str | None, ...]
    value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]


@dataclass(frozen=True, slots=True)
class ContainerCleanupCallableProjection:
    """保存 container cleanup 使用的固定 callable ABI 投影。"""

    elem_callable_abi: str | None = None
    elem_list_elem_callable_abi: str | None = None
    elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None
    elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None
    elem_dict_value_callable_abi: str | None = None
    elem_dict_value_list_elem_callable_abi: str | None = None
    elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    elem_dict_value_tuple_elem_list_elem_callable_abis: (
        tuple[str | None, ...] | None
    ) = None
    elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = (
        None
    )
    elem_dict_value_tuple_elem_dict_value_callable_abis: (
        tuple[str | None, ...] | None
    ) = None
    value_callable_abi: str | None = None
    value_list_elem_callable_abi: str | None = None
    value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None
    value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None


@dataclass
class ContainerCleanupIteratorType(HirUnresolvedType):
    """声明 iterator/view storage lowering 所需的完整 HIR layout metadata。"""

    inner: HirType | None = None
    key: HirType | None = None
    value: HirType | None = None


def optional_container_cleanup_metadata(raw: object) -> ContainerCleanupMetadata:
    """把 MIR 兼容字典收窄为 container cleanup metadata。"""

    if not isinstance(raw, dict):
        return ContainerCleanupMetadata()
    return cast(ContainerCleanupMetadata, cast(object, raw))


def required_cleanup_operand(operand: MirOperand | None) -> MirOperand:
    """返回 cleanup instruction 必需的 MIR operand。"""

    if operand is None:
        raise TypeError("container cleanup requires an operand")
    return operand


def mir_var_from_operand(operand: MirOperand | None) -> MirVar | None:
    """返回 ``var`` operand 携带的 MIR variable。"""

    if operand is None or operand.kind != "var":
        return None
    value = operand.value
    if not isinstance(value, MirVar):
        raise TypeError("var operand must carry MirVar")
    return value


def container_kind(metadata: ContainerCleanupMetadata) -> CleanupContainerKind:
    """返回 container free payload 必需的 runtime kind。"""

    kind = metadata.get("kind")
    if kind is None:
        raise TypeError("container cleanup metadata requires kind")
    return kind


def container_type(metadata: ContainerCleanupMetadata) -> HirType:
    """返回 container free payload 必需的 HIR storage 类型。"""

    hir_type = metadata.get("type")
    if hir_type is None:
        raise TypeError("container cleanup metadata requires type")
    return hir_type


def container_free_keyword_arguments(
    metadata: ContainerCleanupMetadata,
) -> ContainerFreeKeywordArguments:
    """返回 container free emitter 的完整强类型 keyword 参数。"""

    return ContainerFreeKeywordArguments(
        may_unwind=metadata.get("may_unwind", True),
        callable_storage_abi=metadata.get("callable_storage_abi"),
        elem_callable_abi=metadata.get("elem_callable_abi"),
        elem_tuple_elem_callable_abis=metadata.get("elem_tuple_elem_callable_abis"),
        elem_tuple_elem_list_elem_callable_abis=metadata.get(
            "elem_tuple_elem_list_elem_callable_abis"
        ),
        elem_tuple_elem_tuple_elem_callable_abis=metadata.get(
            "elem_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_tuple_elem_dict_value_callable_abis=metadata.get(
            "elem_tuple_elem_dict_value_callable_abis"
        ),
        elem_list_elem_callable_abi=metadata.get("elem_list_elem_callable_abi"),
        elem_dict_value_callable_abi=metadata.get("elem_dict_value_callable_abi"),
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
        value_callable_abi=metadata.get("value_callable_abi"),
        value_list_elem_callable_abi=metadata.get("value_list_elem_callable_abi"),
        value_tuple_elem_callable_abis=metadata.get("value_tuple_elem_callable_abis"),
        value_tuple_elem_list_elem_callable_abis=metadata.get(
            "value_tuple_elem_list_elem_callable_abis"
        ),
        value_tuple_elem_tuple_elem_callable_abis=metadata.get(
            "value_tuple_elem_tuple_elem_callable_abis"
        ),
        value_tuple_elem_dict_value_callable_abis=metadata.get(
            "value_tuple_elem_dict_value_callable_abis"
        ),
    )


def container_child_callable_storage_abi(
    abi: CallableStorageAbi | None,
    kind: CleanupContainerKind,
) -> CallableStorageAbi | None:
    """返回指定 container runtime storage 的递归 child ABI。"""

    if abi is None:
        return None
    expected_kind = "dict_value" if kind == "dict" else kind
    return abi.child(expected_kind)


def container_cleanup_callable_projection(
    abi: CallableStorageAbi | None,
) -> ContainerCleanupCallableProjection:
    """将 recursive container ABI 投影为现有固定 cleanup 参数。"""

    projected = cast(
        _ProjectedContainerCallableFields,
        cast(object, project_callable_storage_fields_for_abi(abi)),
    )
    return ContainerCleanupCallableProjection(
        elem_callable_abi=projected.get("elem_callable_abi"),
        elem_list_elem_callable_abi=projected.get("elem_list_elem_callable_abi"),
        elem_tuple_elem_callable_abis=projected.get("elem_tuple_elem_callable_abis"),
        elem_tuple_elem_list_elem_callable_abis=projected.get(
            "elem_tuple_elem_list_elem_callable_abis"
        ),
        elem_tuple_elem_tuple_elem_callable_abis=projected.get(
            "elem_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_tuple_elem_dict_value_callable_abis=projected.get(
            "elem_tuple_elem_dict_value_callable_abis"
        ),
        elem_dict_value_callable_abi=projected.get("elem_dict_value_callable_abi"),
        elem_dict_value_list_elem_callable_abi=projected.get(
            "elem_dict_value_list_elem_callable_abi"
        ),
        elem_dict_value_tuple_elem_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_list_elem_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_list_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_tuple_elem_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_dict_value_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_dict_value_callable_abis"
        ),
        value_callable_abi=projected.get("value_callable_abi"),
        value_list_elem_callable_abi=projected.get("value_list_elem_callable_abi"),
        value_tuple_elem_callable_abis=projected.get("value_tuple_elem_callable_abis"),
        value_tuple_elem_list_elem_callable_abis=projected.get(
            "value_tuple_elem_list_elem_callable_abis"
        ),
        value_tuple_elem_tuple_elem_callable_abis=projected.get(
            "value_tuple_elem_tuple_elem_callable_abis"
        ),
        value_tuple_elem_dict_value_callable_abis=projected.get(
            "value_tuple_elem_dict_value_callable_abis"
        ),
    )


def iterator_type_layout(hir_type: HirType) -> ContainerCleanupIteratorType:
    """收窄 iterator/view HIR 类型，并复制 producer 已声明的 layout metadata。"""

    if not isinstance(hir_type, HirUnresolvedType):
        raise TypeError(f"Unsupported iterator cleanup type: {hir_type}")
    if hir_type.name.startswith(("list.", "set.", "array.")):
        inner = hir_type.iterator_metadata.inner
        if inner is None:
            raise TypeError(f"{hir_type} is missing its iterator element type")
        return ContainerCleanupIteratorType(name=hir_type.name, inner=inner)
    if hir_type.name.startswith("dict."):
        if ".iterator" in hir_type.name:
            key = hir_type.iterator_metadata.key
            value = hir_type.iterator_metadata.value
        else:
            key = hir_type.dict_view_metadata.key
            value = hir_type.dict_view_metadata.value
        if key is None or value is None:
            raise TypeError(f"{hir_type} is missing its key/value type")
        return ContainerCleanupIteratorType(
            name=hir_type.name,
            key=key,
            value=value,
        )
    return ContainerCleanupIteratorType(name=hir_type.name)
