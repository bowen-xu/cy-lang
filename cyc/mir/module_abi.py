"""Module-level ABI metadata shared across MIR lowering and codegen."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = [
    "ClassCallableFieldStorageMetadata",
    "MirCallableAbiMetadata",
]


@dataclass(frozen=True, slots=True)
class ClassCallableFieldStorageMetadata:
    """Storage layout for callable fields of a class."""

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
    """Authoritative module-level ABI metadata for callable storage and vref wrappers."""

    class_callable_field_storage: dict[
        str,
        ClassCallableFieldStorageMetadata,
    ] = field(default_factory=dict)
    vref_clean_callable_param_indices: dict[int, frozenset[int]] = field(
        default_factory=dict
    )
