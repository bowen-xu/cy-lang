"""Define metadata and IR layout contracts for list container lowering."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypedDict, cast

from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirLiteral,
    HirRefType,
    HirType,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar

__all__: list[str] = [
    "ListContainerElementTypeMetadata",
    "ListContainerMetadata",
    "ListElementCallableProjection",
    "array_element_llvm_type",
    "array_element_storage_abi",
    "bind_list_element_variable_metadata",
    "bind_list_variable_metadata",
    "dict_value_storage_abi",
    "list_container_instruction_metadata",
    "list_element_storage_abi",
    "mir_var_operand_value",
    "projected_list_container_metadata",
    "projected_list_element_metadata",
    "required_destination",
    "required_element_type",
    "required_lhs",
    "resolved_array_size",
]


_NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]


class ListContainerMetadata(TypedDict, total=False):
    """Describe fixed payload and callable ABI fields carried by list MIR instructions."""

    type: HirType
    elem_type: HirType
    values: list[MirVar]
    value: MirVar
    index: MirVar
    initialized: bool
    right: MirVar
    start: MirVar
    stop: MirVar
    step: MirVar
    replacement: MirVar
    transactional: bool
    has_start: bool | MirVar
    has_stop: bool | MirVar
    callable_storage_abi: CallableStorageAbi
    callable_abi: str
    elem_callable_abi: str
    elem_ref_inner_callable_abi: str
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


class ListContainerElementTypeMetadata(TypedDict):
    """Describe the full keyword arguments for list element LLVM layout."""

    callable_storage_abi: CallableStorageAbi | None
    clean_callable: bool
    ref_inner_callable_abi: str | None
    tuple_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None


class _ArrayLLVMTypeLike(Protocol):
    """Declare the element type interface for a backend array type."""

    element: object


@dataclass(frozen=True, slots=True)
class ListElementCallableProjection:
    """Store the fixed-depth callable ABI projection for a list element."""

    elem_callable_abi: str | None = None
    elem_list_elem_callable_abi: str | None = None
    elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None
    elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None
    elem_dict_value_callable_abi: str | None = None
    elem_dict_value_list_elem_callable_abi: str | None = None
    elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None
    elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None


def projected_list_container_metadata(
    metadata: ListContainerMetadata,
) -> ListContainerMetadata:
    """Augment fixed list field projection with the recursive callable ABI."""

    abi = metadata.get("callable_storage_abi")
    if abi is None:
        return metadata
    expanded = dict(cast(dict[str, object], cast(object, metadata)))
    for key, value in project_callable_storage_fields_for_abi(abi).items():
        if value is not None:
            expanded[key] = value
    return cast(ListContainerMetadata, cast(object, expanded))


def list_container_instruction_metadata(instr: MirInstr) -> ListContainerMetadata:
    """Parse the list payload of a MIR instruction and apply recursive ABI projection."""

    raw = instr.rhs.value if instr.rhs is not None else None
    if not isinstance(raw, dict):
        return ListContainerMetadata()
    metadata = cast(ListContainerMetadata, cast(object, raw))
    return projected_list_container_metadata(metadata)


def mir_var_operand_value(operand: MirOperand | None) -> MirVar | None:
    """Return the MIR variable carried by the ``var`` operand."""

    if operand is None or operand.kind != "var":
        return None
    value = operand.value
    if not isinstance(value, MirVar):
        raise TypeError("list var operand must carry MirVar")
    return value


def required_destination(instr: MirInstr) -> MirVar:
    """Return the required destination MIR variable for a list instruction."""

    if instr.dest is None:
        raise TypeError(f"{instr.opcode.name} requires a destination")
    return instr.dest


def required_lhs(instr: MirInstr) -> MirOperand:
    """Return the required left operand for a list instruction."""

    if instr.lhs is None:
        raise TypeError(f"{instr.opcode.name} requires a left operand")
    return instr.lhs


def required_element_type(metadata: ListContainerMetadata) -> HirType:
    """Return the required element HIR type from the list payload."""

    elem_type = metadata.get("elem_type")
    if elem_type is None:
        raise TypeError("list instruction requires elem_type metadata")
    return elem_type


def resolved_array_size(array_type: HirArrayType) -> int:
    """Return the array length already resolved during codegen."""

    size = array_type.size
    if isinstance(size, int):
        return size
    if isinstance(size, HirLiteral) and isinstance(size.value, int):
        return size.value
    raise TypeError(f"Cannot copy array value without concrete size: {array_type}")


def array_element_llvm_type(array_type: object) -> object:
    """Return the element LLVM type of a provider array type."""

    return cast(_ArrayLLVMTypeLike, array_type).element


def projected_list_element_metadata(
    storage_abi: CallableStorageAbi | None,
    source_var: MirVar | None,
) -> ListElementCallableProjection:
    """Merge the recursive ABI projection with the list element metadata of a MIR value."""

    projected_abi = CallableStorageAbi.list(storage_abi) if storage_abi is not None else None
    projected = cast(
        ListContainerMetadata,
        cast(object, project_callable_storage_fields_for_abi(projected_abi)),
    )
    return ListElementCallableProjection(
        elem_callable_abi=projected.get("elem_callable_abi")
        or (source_var.list_elem_callable_abi if source_var else None),
        elem_list_elem_callable_abi=projected.get("elem_list_elem_callable_abi")
        or (source_var.list_elem_list_elem_callable_abi if source_var else None),
        elem_tuple_elem_callable_abis=projected.get("elem_tuple_elem_callable_abis")
        or (source_var.list_elem_tuple_elem_callable_abis if source_var else None),
        elem_tuple_elem_list_elem_callable_abis=projected.get(
            "elem_tuple_elem_list_elem_callable_abis"
        )
        or (source_var.list_elem_tuple_elem_list_elem_callable_abis if source_var else None),
        elem_tuple_elem_tuple_elem_callable_abis=projected.get(
            "elem_tuple_elem_tuple_elem_callable_abis"
        )
        or (source_var.list_elem_tuple_elem_tuple_elem_callable_abis if source_var else None),
        elem_tuple_elem_dict_value_callable_abis=projected.get(
            "elem_tuple_elem_dict_value_callable_abis"
        )
        or (source_var.list_elem_tuple_elem_dict_value_callable_abis if source_var else None),
        elem_dict_value_callable_abi=projected.get("elem_dict_value_callable_abi")
        or (source_var.list_elem_dict_value_callable_abi if source_var else None),
        elem_dict_value_list_elem_callable_abi=projected.get(
            "elem_dict_value_list_elem_callable_abi"
        )
        or (source_var.list_elem_dict_value_list_elem_callable_abi if source_var else None),
        elem_dict_value_tuple_elem_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_callable_abis"
        )
        or (source_var.list_elem_dict_value_tuple_elem_callable_abis if source_var else None),
        elem_dict_value_tuple_elem_list_elem_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_list_elem_callable_abis"
        )
        or (
            source_var.list_elem_dict_value_tuple_elem_list_elem_callable_abis
            if source_var
            else None
        ),
        elem_dict_value_tuple_elem_tuple_elem_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
        )
        or (
            source_var.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis
            if source_var
            else None
        ),
        elem_dict_value_tuple_elem_dict_value_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_dict_value_callable_abis"
        )
        or (
            source_var.list_elem_dict_value_tuple_elem_dict_value_callable_abis
            if source_var
            else None
        ),
    )


def list_element_storage_abi(
    storage_abi: CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """Return the element callable ABI of list storage."""

    return storage_abi.child("list") if storage_abi is not None else None


def dict_value_storage_abi(
    storage_abi: CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """Return the value callable ABI of dict storage."""

    return storage_abi.child("dict_value") if storage_abi is not None else None


def array_element_storage_abi(
    array_type: HirArrayType,
    storage_abi: CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """Return the element callable ABI of array storage."""

    resolved_abi = storage_abi or clean_callable_storage_abi_for_type(array_type)
    return resolved_abi.child("array") if resolved_abi is not None else None


def bind_list_variable_metadata(
    var: MirVar,
    metadata: ListContainerMetadata,
) -> None:
    """Bind list-level recursive callable metadata to a MIR variable."""

    projected = projected_list_container_metadata(metadata)
    var.callable_storage_abi = projected.get("callable_storage_abi")
    var.list_elem_callable_abi = projected.get("elem_callable_abi")
    var.list_elem_list_elem_callable_abi = projected.get("elem_list_elem_callable_abi")
    var.list_elem_tuple_elem_callable_abis = projected.get("elem_tuple_elem_callable_abis")
    var.list_elem_tuple_elem_list_elem_callable_abis = projected.get(
        "elem_tuple_elem_list_elem_callable_abis"
    )
    var.list_elem_tuple_elem_tuple_elem_callable_abis = projected.get(
        "elem_tuple_elem_tuple_elem_callable_abis"
    )
    var.list_elem_tuple_elem_dict_value_callable_abis = projected.get(
        "elem_tuple_elem_dict_value_callable_abis"
    )
    var.list_elem_dict_value_callable_abi = projected.get("elem_dict_value_callable_abi")
    var.list_elem_dict_value_list_elem_callable_abi = projected.get(
        "elem_dict_value_list_elem_callable_abi"
    )
    var.list_elem_dict_value_tuple_elem_callable_abis = projected.get(
        "elem_dict_value_tuple_elem_callable_abis"
    )
    var.list_elem_dict_value_tuple_elem_list_elem_callable_abis = projected.get(
        "elem_dict_value_tuple_elem_list_elem_callable_abis"
    )
    var.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = projected.get(
        "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
    )
    var.list_elem_dict_value_tuple_elem_dict_value_callable_abis = projected.get(
        "elem_dict_value_tuple_elem_dict_value_callable_abis"
    )


def bind_list_element_variable_metadata(
    var: MirVar,
    metadata: ListContainerMetadata,
) -> None:
    """Bind list element recursive callable metadata to a MIR variable."""

    projected = projected_list_container_metadata(metadata)
    element_abi = list_element_storage_abi(projected.get("callable_storage_abi"))
    var.callable_storage_abi = element_abi
    var.callable_abi = projected.get("elem_callable_abi")
    element_type = projected.get("elem_type")
    if isinstance(element_type, (HirRefType, HirCrefType)) and isinstance(
        element_type.inner, HirFuncType
    ):
        ref_child = element_abi.child("ref") if element_abi is not None else None
        if projected.get("elem_ref_inner_callable_abi") == "clean" or (
            ref_child is not None and ref_child.kind == "callable"
        ):
            var.ref_inner_callable_abi = "clean"
    if isinstance(element_type, HirListType):
        if isinstance(element_type.inner, HirFuncType):
            var.list_elem_callable_abi = projected.get("elem_list_elem_callable_abi")
        elif isinstance(element_type.inner, HirListType):
            var.list_elem_list_elem_callable_abi = projected.get("elem_list_elem_callable_abi")
        elif isinstance(element_type.inner, HirDictType):
            inner_value = element_type.inner.value
            legacy_abi = projected.get("elem_list_elem_callable_abi")
            var.list_elem_dict_value_callable_abi = (
                legacy_abi if isinstance(inner_value, HirFuncType) else None
            )
            var.list_elem_dict_value_list_elem_callable_abi = (
                legacy_abi if isinstance(inner_value, (HirListType, HirDictType)) else None
            )
    var.tuple_elem_callable_abis = projected.get("elem_tuple_elem_callable_abis")
    var.tuple_elem_list_elem_callable_abis = projected.get(
        "elem_tuple_elem_list_elem_callable_abis"
    )
    var.tuple_elem_tuple_elem_callable_abis = projected.get(
        "elem_tuple_elem_tuple_elem_callable_abis"
    )
    var.tuple_elem_dict_value_callable_abis = projected.get(
        "elem_tuple_elem_dict_value_callable_abis"
    )
    var.dict_value_callable_abi = projected.get("elem_dict_value_callable_abi")
    var.dict_value_list_elem_callable_abi = projected.get("elem_dict_value_list_elem_callable_abi")
    var.dict_value_tuple_elem_callable_abis = projected.get(
        "elem_dict_value_tuple_elem_callable_abis"
    )
    var.dict_value_tuple_elem_list_elem_callable_abis = projected.get(
        "elem_dict_value_tuple_elem_list_elem_callable_abis"
    )
    var.dict_value_tuple_elem_tuple_elem_callable_abis = projected.get(
        "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
    )
    var.dict_value_tuple_elem_dict_value_callable_abis = projected.get(
        "elem_dict_value_tuple_elem_dict_value_callable_abis"
    )
