"""Typed cleanup payload models shared by MIR cleanup fragments."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, NamedTuple, NotRequired, TypedDict, cast

from cyc.hir.nodes import (
    HirArrayType,
    HirFuncType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirVariantType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirBasicBlock, MirFunction, MirVar

__all__: list[str] = [
    "AggregateCleanupMetadata",
    "ArrayCleanupPayload",
    "CallableCleanupPayload",
    "ClassCleanupMetadata",
    "CleanupContainerKind",
    "CleanupEntry",
    "CleanupKind",
    "CleanupLoopInfo",
    "CleanupMetadata",
    "ContainerFreePayload",
    "IteratorFreePayload",
    "TupleCleanupPayload",
    "VariantCleanupPayload",
    "mir_callable_storage_abi",
    "mir_hir_type",
    "required_class_cleanup_metadata",
    "required_current_block",
    "required_current_function",
]


CleanupContainerKind = Literal["list", "dict", "set"]
CleanupKind = Literal[
    "class",
    "variant",
    "tuple",
    "list",
    "dict",
    "set",
    "array",
    "callable",
    "iterator",
    "dict_view",
    "type_object_owned_result",
]
CleanupRangeContext = tuple[int, int]


@dataclass(frozen=True, slots=True)
class ClassCleanupMetadata:
    """记录 class cleanup 的类型名与可选初始化 guard。"""

    class_name: str | None
    initialized_flag: MirVar | None = None


@dataclass(frozen=True, slots=True)
class AggregateCleanupMetadata:
    """记录聚合类型和运行期所有权状态。"""

    value_type: HirType
    initialized_flag: MirVar


CleanupMetadata = HirType | str | ClassCleanupMetadata | AggregateCleanupMetadata | None


class CleanupEntry(NamedTuple):
    """记录一个按逆序执行的 scoped cleanup 项。"""

    kind: CleanupKind
    variable_name: str
    metadata: CleanupMetadata


# ``continue`` 是既有 loop-info ABI 键，functional TypedDict 保留该关键字字段。
CleanupLoopInfo = TypedDict(
    "CleanupLoopInfo",
    {
        "merge": str,
        "continue": str,
        "cleanup_start": int,
        "break_emitted": bool,
        "dynamic_mark": NotRequired[MirVar | None],
    },
)


def required_class_cleanup_metadata(entry: CleanupEntry) -> ClassCleanupMetadata:
    """把 class cleanup 项收窄为统一 metadata 模型。"""

    if isinstance(entry.metadata, ClassCleanupMetadata):
        return entry.metadata
    if entry.metadata is None or isinstance(entry.metadata, str):
        return ClassCleanupMetadata(class_name=entry.metadata)
    raise TypeError("class cleanup requires class-name metadata")


@dataclass(frozen=True, slots=True)
class ContainerFreePayload:
    """封装 container free 的稳定类型与 callable metadata。"""

    kind: CleanupContainerKind
    container_type: HirType
    callable_metadata: Mapping[str, object]
    active_unwind: bool = False

    def as_metadata(self) -> dict[str, object]:
        """生成现有 MIR/Codegen 边界消费的 metadata。"""

        metadata: dict[str, object] = {
            "kind": self.kind,
            "type": self.container_type,
            **self.callable_metadata,
        }
        if self.active_unwind:
            # 仅活动异常清理携带该键，普通 cleanup wrapper 的身份保持不变。
            metadata["active_unwind"] = True
        return metadata


@dataclass(frozen=True, slots=True)
class IteratorFreePayload:
    """封装 iterator/dict-view free 的类型与容器 callable metadata。"""

    value_type: HirType
    callable_metadata: Mapping[str, object]

    def as_metadata(self) -> dict[str, object]:
        """生成现有 MIR/Codegen 边界消费的 metadata。"""

        return {
            "type": self.value_type,
            **self.callable_metadata,
        }


class CallableCleanupPayload(TypedDict):
    """描述 callable cleanup 的静态函数类型。"""

    type: HirFuncType
    active_unwind: NotRequired[bool]


class VariantCleanupPayload(TypedDict):
    """描述 variant cleanup 的成员递归 callable ABI。"""

    variant_type: HirVariantType | HirUnionType
    member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
    active_unwind: NotRequired[bool]


class ArrayCleanupPayload(TypedDict):
    """描述已构造 array 元素的 cleanup 边界。"""

    array_type: HirArrayType
    callable_storage_abi: CallableStorageAbi | None
    constructed_count: int
    owns_storage: bool
    active_unwind: NotRequired[bool]
    guarded_elements: NotRequired[bool]


class TupleCleanupPayload(TypedDict):
    """描述 tuple cleanup 的递归 callable ABI。"""

    tuple_type: HirTupleType
    callable_storage_abi: CallableStorageAbi | None
    tuple_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    )
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None
    active_unwind: NotRequired[bool]


def mir_callable_storage_abi(variable: MirVar) -> CallableStorageAbi | None:
    """校验 MIR 变量携带的递归 callable storage ABI。"""

    value = cast(object, variable.callable_storage_abi)
    if value is None or isinstance(value, CallableStorageAbi):
        return value
    raise TypeError("MIR variable has invalid callable storage ABI metadata")


def mir_hir_type(variable: MirVar) -> HirType | None:
    """把 MIR 变量的兼容类型字段收窄为 HIR 类型。"""

    value = cast(object, variable.type)
    return value if isinstance(value, HirType) else None


def required_current_function(function: MirFunction | None) -> MirFunction:
    """返回当前活动 MIR 函数。"""

    if function is None:
        raise RuntimeError("cleanup lowering requires an active MIR function")
    return function


def required_current_block(block: MirBasicBlock | None) -> MirBasicBlock:
    """返回当前活动 MIR basic block。"""

    if block is None:
        raise RuntimeError("cleanup lowering requires an active MIR basic block")
    return block
