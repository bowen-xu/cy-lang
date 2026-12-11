"""Defines the MIR payload and callable ABI contracts for dict container lowering."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypedDict, cast

from cyc.codegen.callable_storage_meta import (
    bind_dict_metadata_from_meta,
    bind_dict_value_metadata_from_meta,
)
from cyc.hir.nodes import HirDictType, HirType
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar

__all__: list[str] = [
    "DictContainerMetadata",
    "DictValueCallableProjection",
    "DictValueTypeMetadata",
    "bind_dict_value_variable_metadata",
    "bind_dict_variable_metadata",
    "dict_value_storage_abi",
    "mir_variable_operand",
    "projected_dict_container_metadata",
    "projected_dict_value_metadata",
    "required_destination",
    "required_dict_type",
    "required_key_type",
    "required_lhs",
    "required_value_type",
]

type _NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]


class DictContainerMetadata(TypedDict, total=False):
    """Describes the fixed payload and value callable ABI fields of dict MIR instructions."""

    type: HirType
    key_type: HirType
    value_type: HirType
    entries: list[tuple[MirVar, MirVar]]
    key: MirVar
    value: MirVar
    index: MirVar
    callable_storage_abi: CallableStorageAbi
    value_callable_abi: str
    value_ref_inner_callable_abi: str
    value_list_elem_callable_abi: str
    value_tuple_elem_callable_abis: tuple[str | None, ...]
    value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]


class DictValueTypeMetadata(TypedDict):
    """Describes the complete keyword arguments required for the dict value LLVM layout."""

    callable_storage_abi: CallableStorageAbi | None
    clean_callable: bool
    ref_inner_callable_abi: str | None
    tuple_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None


@dataclass(frozen=True, slots=True)
class DictValueCallableProjection:
    """Holds the fixed-depth callable ABI projection for a dict value."""

    value_callable_abi: str | None = None
    value_list_elem_callable_abi: str | None = None
    value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None
    value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None


def projected_dict_container_metadata(
    metadata: DictContainerMetadata,
) -> DictContainerMetadata:
    """Augments the dict value fixed-field projection with recursive callable ABI metadata."""

    abi = metadata.get("callable_storage_abi")
    if abi is None:
        return metadata
    expanded = dict(cast(dict[str, object], cast(object, metadata)))
    for key, value in project_callable_storage_fields_for_abi(abi).items():
        if value is not None:
            expanded[key] = value
    return cast(DictContainerMetadata, cast(object, expanded))


def dict_value_storage_abi(
    source: DictContainerMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """Returns the value callable ABI subtree for dict storage."""

    abi = source.get("callable_storage_abi") if isinstance(source, dict) else source
    return abi.child("dict_value") if abi is not None else None


def projected_dict_value_metadata(
    value_storage_abi: CallableStorageAbi | None,
    source_var: MirVar | None,
) -> DictValueCallableProjection:
    """Merges the recursive ABI projection with the dict value metadata of a MIR value."""

    projected_abi = (
        CallableStorageAbi.dict_value(value_storage_abi)
        if value_storage_abi is not None
        else None
    )
    projected = cast(
        DictContainerMetadata,
        cast(object, project_callable_storage_fields_for_abi(projected_abi)),
    )
    return DictValueCallableProjection(
        value_callable_abi=projected.get("value_callable_abi")
        or (source_var.dict_value_callable_abi if source_var else None),
        value_list_elem_callable_abi=projected.get("value_list_elem_callable_abi")
        or (source_var.dict_value_list_elem_callable_abi if source_var else None),
        value_tuple_elem_callable_abis=projected.get("value_tuple_elem_callable_abis")
        or (source_var.dict_value_tuple_elem_callable_abis if source_var else None),
        value_tuple_elem_list_elem_callable_abis=projected.get(
            "value_tuple_elem_list_elem_callable_abis"
        )
        or (
            source_var.dict_value_tuple_elem_list_elem_callable_abis
            if source_var
            else None
        ),
        value_tuple_elem_tuple_elem_callable_abis=projected.get(
            "value_tuple_elem_tuple_elem_callable_abis"
        )
        or (
            source_var.dict_value_tuple_elem_tuple_elem_callable_abis
            if source_var
            else None
        ),
        value_tuple_elem_dict_value_callable_abis=projected.get(
            "value_tuple_elem_dict_value_callable_abis"
        )
        or (
            source_var.dict_value_tuple_elem_dict_value_callable_abis
            if source_var
            else None
        ),
    )


def required_destination(instr: MirInstr) -> MirVar:
    """Returns the required destination MIR variable for a dict instruction."""

    if instr.dest is None:
        raise TypeError(f"{instr.opcode.name} requires a destination")
    return instr.dest


def required_lhs(instr: MirInstr) -> MirOperand:
    """Returns the required left operand for a dict instruction."""

    if instr.lhs is None:
        raise TypeError(f"{instr.opcode.name} requires a left operand")
    return instr.lhs


def required_key_type(metadata: DictContainerMetadata) -> HirType:
    """Returns the required key HIR type for a dict payload."""

    key_type = metadata.get("key_type")
    if key_type is None:
        raise TypeError("dict instruction requires key_type metadata")
    return key_type


def required_value_type(metadata: DictContainerMetadata) -> HirType:
    """Returns the required value HIR type for a dict payload."""

    value_type = metadata.get("value_type")
    if value_type is None:
        raise TypeError("dict instruction requires value_type metadata")
    return value_type


def required_dict_type(metadata: DictContainerMetadata) -> HirDictType:
    """Returns the required dict HIR type for a DICT_COPY payload."""

    dict_type = metadata.get("type")
    if not isinstance(dict_type, HirDictType):
        raise TypeError("DICT_COPY requires HirDictType metadata")
    return dict_type


def mir_variable_operand(variable: MirVar | None, role: str) -> MirOperand:
    """Constructs the operand for a required MIR variable in a dict payload."""

    if variable is None:
        raise TypeError(f"dict instruction requires {role} variable metadata")
    return MirOperand(kind="var", value=variable)


def bind_dict_variable_metadata(
    var: MirVar,
    metadata: DictContainerMetadata,
) -> None:
    """Binds dict-level callable metadata to a MIR variable."""

    raw_metadata = cast(dict[str, object], cast(object, metadata))
    bind_dict_metadata_from_meta(var, raw_metadata)


def bind_dict_value_variable_metadata(
    var: MirVar,
    metadata: DictContainerMetadata,
) -> None:
    """Binds dict value callable metadata to a MIR variable."""

    raw_metadata = cast(dict[str, object], cast(object, metadata))
    bind_dict_value_metadata_from_meta(var, raw_metadata)
