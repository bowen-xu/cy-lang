"""定义 dict container lowering 的 MIR payload 与 callable ABI 契约。"""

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
    """描述 dict MIR 指令的固定 payload 与 value callable ABI 字段。"""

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
    """描述 dict value LLVM layout 所需的完整 keyword 参数。"""

    callable_storage_abi: CallableStorageAbi | None
    clean_callable: bool
    ref_inner_callable_abi: str | None
    tuple_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None


@dataclass(frozen=True, slots=True)
class DictValueCallableProjection:
    """保存 dict value 固定深度 callable ABI 投影。"""

    value_callable_abi: str | None = None
    value_list_elem_callable_abi: str | None = None
    value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None
    value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None


def projected_dict_container_metadata(
    metadata: DictContainerMetadata,
) -> DictContainerMetadata:
    """以 recursive callable ABI 补齐 dict value 固定字段投影。"""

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
    """返回 dict storage 的 value callable ABI 子树。"""

    abi = source.get("callable_storage_abi") if isinstance(source, dict) else source
    return abi.child("dict_value") if abi is not None else None


def projected_dict_value_metadata(
    value_storage_abi: CallableStorageAbi | None,
    source_var: MirVar | None,
) -> DictValueCallableProjection:
    """合并 recursive ABI 投影与 MIR value 的 dict value metadata。"""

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
    """返回 dict instruction 必需的目标 MIR variable。"""

    if instr.dest is None:
        raise TypeError(f"{instr.opcode.name} requires a destination")
    return instr.dest


def required_lhs(instr: MirInstr) -> MirOperand:
    """返回 dict instruction 必需的左操作数。"""

    if instr.lhs is None:
        raise TypeError(f"{instr.opcode.name} requires a left operand")
    return instr.lhs


def required_key_type(metadata: DictContainerMetadata) -> HirType:
    """返回 dict payload 必需的 key HIR 类型。"""

    key_type = metadata.get("key_type")
    if key_type is None:
        raise TypeError("dict instruction requires key_type metadata")
    return key_type


def required_value_type(metadata: DictContainerMetadata) -> HirType:
    """返回 dict payload 必需的 value HIR 类型。"""

    value_type = metadata.get("value_type")
    if value_type is None:
        raise TypeError("dict instruction requires value_type metadata")
    return value_type


def required_dict_type(metadata: DictContainerMetadata) -> HirDictType:
    """返回 DICT_COPY payload 必需的 dict HIR 类型。"""

    dict_type = metadata.get("type")
    if not isinstance(dict_type, HirDictType):
        raise TypeError("DICT_COPY requires HirDictType metadata")
    return dict_type


def mir_variable_operand(variable: MirVar | None, role: str) -> MirOperand:
    """构造 dict payload 中必需 MIR variable 的 operand。"""

    if variable is None:
        raise TypeError(f"dict instruction requires {role} variable metadata")
    return MirOperand(kind="var", value=variable)


def bind_dict_variable_metadata(
    var: MirVar,
    metadata: DictContainerMetadata,
) -> None:
    """把 dict-level callable metadata 绑定到 MIR variable。"""

    raw_metadata = cast(dict[str, object], cast(object, metadata))
    bind_dict_metadata_from_meta(var, raw_metadata)


def bind_dict_value_variable_metadata(
    var: MirVar,
    metadata: DictContainerMetadata,
) -> None:
    """把 dict value callable metadata 绑定到 MIR variable。"""

    raw_metadata = cast(dict[str, object], cast(object, metadata))
    bind_dict_value_metadata_from_meta(var, raw_metadata)
