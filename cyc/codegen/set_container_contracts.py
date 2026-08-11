"""定义 set container lowering 的 MIR metadata 与 callable ABI 契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypedDict, cast

from cyc.codegen.callable_storage_meta import (
    bind_set_element_metadata_from_meta,
    bind_set_metadata_from_meta,
)
from cyc.hir.nodes import HirType
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar

__all__: list[str] = [
    "SetContainerElementTypeMetadata",
    "SetContainerMetadata",
    "SetElementCallableProjection",
    "bind_set_element_variable_metadata",
    "bind_set_variable_metadata",
    "projected_set_container_metadata",
    "projected_set_element_metadata",
    "required_destination",
    "required_element_type",
    "required_lhs",
    "set_element_storage_abi",
]


type _NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]


class SetContainerMetadata(TypedDict, total=False):
    """描述 set MIR 指令的固定 payload 与 callable ABI 字段。"""

    type: HirType
    elem_type: HirType
    values: list[MirVar]
    value: MirVar
    index: MirVar
    callable_storage_abi: CallableStorageAbi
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


class SetContainerElementTypeMetadata(TypedDict):
    """描述 set element LLVM layout 所需的完整 keyword 参数。"""

    callable_storage_abi: CallableStorageAbi | None
    clean_callable: bool
    tuple_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None


@dataclass(frozen=True, slots=True)
class SetElementCallableProjection:
    """保存 set element 固定深度 callable ABI 投影。"""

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


def projected_set_container_metadata(
    metadata: SetContainerMetadata,
) -> SetContainerMetadata:
    """以 recursive callable ABI 补齐 set 固定字段投影。"""

    abi = metadata.get("callable_storage_abi")
    if abi is None:
        return metadata
    expanded = dict(cast(dict[str, object], cast(object, metadata)))
    for key, value in project_callable_storage_fields_for_abi(abi).items():
        if value is not None:
            expanded[key] = value
    return cast(SetContainerMetadata, cast(object, expanded))


def set_element_storage_abi(
    source: SetContainerMetadata | CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """返回 set storage 的 element callable ABI 子树。"""

    abi = source.get("callable_storage_abi") if isinstance(source, dict) else source
    return abi.child("set") if abi is not None else None


def required_destination(instr: MirInstr) -> MirVar:
    """返回 set instruction 必需的目标 MIR variable。"""

    if instr.dest is None:
        raise TypeError(f"{instr.opcode.name} requires a destination")
    return instr.dest


def required_lhs(instr: MirInstr) -> MirOperand:
    """返回 set instruction 必需的左操作数。"""

    if instr.lhs is None:
        raise TypeError(f"{instr.opcode.name} requires a left operand")
    return instr.lhs


def required_element_type(metadata: SetContainerMetadata) -> HirType:
    """返回 set payload 必需的元素 HIR 类型。"""

    element_type = metadata.get("elem_type")
    if element_type is None:
        raise TypeError("set instruction requires elem_type metadata")
    return element_type


def bind_set_variable_metadata(var: MirVar, metadata: SetContainerMetadata) -> None:
    """把 set-level callable metadata 绑定到 MIR variable。"""

    raw_metadata = cast(dict[str, object], cast(object, metadata))
    bind_set_metadata_from_meta(var, raw_metadata)


def bind_set_element_variable_metadata(
    var: MirVar,
    metadata: SetContainerMetadata,
    element_storage_abi: CallableStorageAbi | None,
) -> None:
    """把 set element callable metadata 绑定到 MIR variable。"""

    raw_metadata = cast(dict[str, object], cast(object, metadata))
    bind_set_element_metadata_from_meta(
        var,
        raw_metadata,
        element_storage_abi,
    )


def projected_set_element_metadata(
    storage_abi: CallableStorageAbi | None,
    source_var: MirVar | None,
) -> SetElementCallableProjection:
    """合并 recursive ABI 投影与 MIR value 的 set element metadata。"""

    projected_abi = (
        CallableStorageAbi.set(storage_abi) if storage_abi is not None else None
    )
    projected = cast(
        SetContainerMetadata,
        cast(object, project_callable_storage_fields_for_abi(projected_abi)),
    )
    return SetElementCallableProjection(
        elem_callable_abi=projected.get("elem_callable_abi")
        or (source_var.set_elem_callable_abi if source_var else None),
        elem_list_elem_callable_abi=projected.get("elem_list_elem_callable_abi")
        or (source_var.set_elem_list_elem_callable_abi if source_var else None),
        elem_tuple_elem_callable_abis=projected.get("elem_tuple_elem_callable_abis")
        or (source_var.set_elem_tuple_elem_callable_abis if source_var else None),
        elem_tuple_elem_list_elem_callable_abis=projected.get(
            "elem_tuple_elem_list_elem_callable_abis"
        )
        or (
            source_var.set_elem_tuple_elem_list_elem_callable_abis
            if source_var
            else None
        ),
        elem_tuple_elem_tuple_elem_callable_abis=projected.get(
            "elem_tuple_elem_tuple_elem_callable_abis"
        )
        or (
            source_var.set_elem_tuple_elem_tuple_elem_callable_abis
            if source_var
            else None
        ),
        elem_tuple_elem_dict_value_callable_abis=projected.get(
            "elem_tuple_elem_dict_value_callable_abis"
        )
        or (
            source_var.set_elem_tuple_elem_dict_value_callable_abis
            if source_var
            else None
        ),
        elem_dict_value_callable_abi=projected.get("elem_dict_value_callable_abi")
        or (source_var.set_elem_dict_value_callable_abi if source_var else None),
        elem_dict_value_list_elem_callable_abi=projected.get(
            "elem_dict_value_list_elem_callable_abi"
        )
        or (
            source_var.set_elem_dict_value_list_elem_callable_abi
            if source_var
            else None
        ),
        elem_dict_value_tuple_elem_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_callable_abis"
        )
        or (
            source_var.set_elem_dict_value_tuple_elem_callable_abis
            if source_var
            else None
        ),
        elem_dict_value_tuple_elem_list_elem_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_list_elem_callable_abis"
        )
        or (
            source_var.set_elem_dict_value_tuple_elem_list_elem_callable_abis
            if source_var
            else None
        ),
        elem_dict_value_tuple_elem_tuple_elem_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
        )
        or (
            source_var.set_elem_dict_value_tuple_elem_tuple_elem_callable_abis
            if source_var
            else None
        ),
        elem_dict_value_tuple_elem_dict_value_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_dict_value_callable_abis"
        )
        or (
            source_var.set_elem_dict_value_tuple_elem_dict_value_callable_abis
            if source_var
            else None
        ),
    )
