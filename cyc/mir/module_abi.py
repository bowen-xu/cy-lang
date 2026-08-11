"""跨 MIR lowering 与 codegen 的模块级 ABI 元数据。"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = [
    "ClassCallableFieldStorageMetadata",
    "MirCallableAbiMetadata",
]


@dataclass(frozen=True, slots=True)
class ClassCallableFieldStorageMetadata:
    """一个 class 的 callable 字段 storage 布局。"""

    clean_field_names: frozenset[str]
    field_storage_abis: Mapping[str, CallableStorageAbi]
    tuple_field_abis: Mapping[str, tuple[str | None, ...]]
    list_field_abis: Mapping[str, str]
    nested_list_field_abis: Mapping[str, str]
    list_tuple_field_abis: Mapping[str, tuple[str | None, ...]]
    dict_field_abis: Mapping[str, str]
    dict_list_field_abis: Mapping[str, str]
    dict_tuple_field_abis: Mapping[str, tuple[str | None, ...]]


@dataclass(slots=True)
class MirCallableAbiMetadata:
    """模块内 callable storage 与 vref wrapper 的权威 ABI 元数据。"""

    class_callable_field_storage: dict[
        str,
        ClassCallableFieldStorageMetadata,
    ] = field(default_factory=dict)
    vref_clean_callable_param_indices: dict[int, frozenset[int]] = field(
        default_factory=dict
    )
