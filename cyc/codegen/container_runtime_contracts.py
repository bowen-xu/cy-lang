"""定义 container runtime fragments 的静态 IR 与 metadata 契约。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, TypedDict, cast

from cyc.hir.nodes import HirFunction, HirType
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)

__all__: list[str] = [
    "ContainerIRFunctionLike",
    "ContainerIRIntegerTypeLike",
    "ContainerIRPhiLike",
    "ContainerIRValueLike",
    "ContainerLifecycleCallableMetadata",
    "container_lifecycle_callable_metadata",
    "ir_integer_width",
    "ir_value_type",
    "optional_ir_pointer_pointee",
    "resolve_class_callback_overload",
    "variant_member_callable_storage_abi",
    "variant_member_callable_storage_abis",
]


class ContainerIRValueLike(Protocol):
    """声明 container runtime emitter 消费的 backend value 最小接口。"""

    type: object
    name: str


class ContainerIRFunctionLike(ContainerIRValueLike, Protocol):
    """声明 container runtime callback function 的 backend 接口。"""


class ContainerIRPhiLike(ContainerIRValueLike, Protocol):
    """声明 container runtime 控制流汇合节点的 backend 接口。"""

    def add_incoming(self, value: object, block: object) -> None:
        """登记一个前驱 block 及其值。"""

        ...


class ContainerIRIntegerTypeLike(Protocol):
    """声明 integer LLVM type 的 ABI width 接口。"""

    width: int


class _ContainerIRPointerTypeLike(Protocol):
    """声明 provider 可选传播的 pointee metadata。"""

    pointee: object


class _ClassCallbackOverloadsLike(Protocol):
    """声明 class callback 解析使用的 overload 最小接口。"""

    def resolve(
        self,
        arg_types: list[HirType],
        kwargs: dict[str, HirType],
        *,
        resolve_type: Callable[[HirType], HirType],
        check_assignable: Callable[[HirType, HirType], None],
        skip_self: bool,
    ) -> HirFunction | None:
        """解析与参数类型匹配的 callback overload。"""

        ...


class _ProjectedCallableStorageFields(TypedDict, total=False):
    """描述 recursive ABI 到固定 cleanup 参数的兼容投影。"""

    callable_abi: str
    tuple_elem_callable_abis: tuple[str | None, ...]
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    tuple_elem_tuple_elem_callable_abis: tuple[
        tuple[str | None, ...] | None,
        ...,
    ]
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...]


@dataclass(frozen=True, slots=True)
class ContainerLifecycleCallableMetadata:
    """保存容器 lifecycle callback 使用的固定 callable metadata。"""

    callable_abi: str | None = None
    tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    tuple_elem_tuple_elem_callable_abis: (
        tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None
    ) = None
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None


def ir_value_type(value: ContainerIRValueLike) -> object:
    """返回 backend value 的 LLVM 类型句柄。"""

    return value.type


def ir_integer_width(typ: object) -> int:
    """返回已经由 provider 确认为 integer type 的位宽。"""

    return cast(ContainerIRIntegerTypeLike, typ).width


def optional_ir_pointer_pointee(typ: object) -> object | None:
    """读取 opaque pointer 可选的 Cy pointee metadata。

    Native provider 的合法 opaque pointer 通过 ``AttributeError`` 表示 metadata
    未传播；调用方继续使用已解析的 HIR layout。
    """

    try:
        return cast(_ContainerIRPointerTypeLike, typ).pointee
    except AttributeError:
        return None


def resolve_class_callback_overload(
    overloads: object,
    arg_types: list[HirType],
    check_assignable: Callable[[HirType, HirType], None],
) -> HirFunction | None:
    """解析 class callback overload，并固定 zero-cost callback 调用形态。"""

    resolver = cast(_ClassCallbackOverloadsLike, overloads)
    return resolver.resolve(
        arg_types,
        {},
        resolve_type=lambda typ: typ,
        check_assignable=check_assignable,
        skip_self=True,
    )


def container_lifecycle_callable_metadata(
    abi: CallableStorageAbi,
) -> ContainerLifecycleCallableMetadata:
    """将 recursive callable ABI 投影为 cleanup callback 的固定参数。"""

    projected = cast(
        _ProjectedCallableStorageFields,
        cast(object, project_callable_storage_fields_for_abi(abi)),
    )
    return ContainerLifecycleCallableMetadata(
        callable_abi=projected.get("callable_abi"),
        tuple_elem_callable_abis=projected.get("tuple_elem_callable_abis"),
        tuple_elem_list_elem_callable_abis=projected.get(
            "tuple_elem_list_elem_callable_abis"
        ),
        tuple_elem_tuple_elem_callable_abis=projected.get(
            "tuple_elem_tuple_elem_callable_abis"
        ),
        tuple_elem_dict_value_callable_abis=projected.get(
            "tuple_elem_dict_value_callable_abis"
        ),
    )


def variant_member_callable_storage_abis(
    abi: CallableStorageAbi | None,
) -> tuple[CallableStorageAbi | None, ...] | None:
    """返回 variant-family 各成员的 callable storage ABI。"""

    if abi is None or abi.kind != "variant":
        return None
    return abi.children_for("variant")


def variant_member_callable_storage_abi(
    member_abis: tuple[CallableStorageAbi | None, ...] | None,
    index: int,
) -> CallableStorageAbi | None:
    """返回指定 variant 成员的 callable storage ABI。"""

    if member_abis is None or index < 0 or index >= len(member_abis):
        return None
    return member_abis[index]
