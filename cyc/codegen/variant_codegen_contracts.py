"""Define metadata, type, and IR value contracts for variant lowering."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypedDict, cast

from cyc.codegen import callable_storage_meta
from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.hir.nodes import HirTupleType, HirType, HirUnionType, HirVariantType
from cyc.hir.type_identity import CanonicalTypeKey, semantic_type_key
from cyc.hir.type_normalization import (
    is_variant_family_type,
    normalize_variant_family_type,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar

__all__: list[str] = [
    "VariantCleanupMetadata",
    "VariantInstructionMetadata",
    "bind_variant_storage_metadata",
    "bind_variant_tuple_metadata",
    "ir_value_type",
    "mir_var_hir_type",
    "mir_var_operand_value",
    "normalize_variant_member_callable_storage_abis",
    "normalize_variant_type",
    "required_destination",
    "required_lhs",
    "tuple_child_cleanup_metadata",
    "variant_instruction_metadata",
    "variant_member_callable_storage_abi",
    "variant_member_callable_storage_abis",
    "variant_members",
]

_NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]


class VariantInstructionMetadata(TypedDict, total=False):
    """Describe the fixed payload and callable ABI carried by variant/tuple MIR instructions."""

    type: HirType
    variant_type: HirType
    tuple_type: HirTupleType
    array_type: HirType
    member_type: HirType
    value_type: HirType
    selected_index: int
    member_index: int
    type_ids: list[int]
    member_results: list[int]
    callable_storage_abi: CallableStorageAbi
    member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
    callable_abi: str
    list_elem_callable_abi: str
    tuple_elem_callable_abis: tuple[str | None, ...]
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
    dict_value_callable_abi: str


class VariantCleanupMetadata(TypedDict):
    """Describe the full keyword arguments for recursive owned-value cleanup."""

    callable_storage_abi: CallableStorageAbi | None
    callable_abi: str | None
    list_elem_callable_abi: str | None
    tuple_elem_callable_abis: tuple[str | None, ...] | None
    dict_value_callable_abi: str | None


def variant_instruction_metadata(instr: MirInstr) -> VariantInstructionMetadata:
    """Parse MIR instruction metadata and project recursive callable ABI fields."""

    raw = instr.rhs.value if instr.rhs is not None else None
    if not isinstance(raw, dict):
        return VariantInstructionMetadata()
    metadata = cast(VariantInstructionMetadata, cast(object, raw))
    abi = metadata.get("callable_storage_abi")
    if abi is None:
        return metadata
    expanded = dict(cast(dict[str, object], cast(object, metadata)))
    for key, value in project_callable_storage_fields_for_abi(abi).items():
        if value is not None:
            expanded[key] = value
    return cast(VariantInstructionMetadata, cast(object, expanded))


def required_destination(instr: MirInstr) -> MirVar:
    """Return the required destination MIR variable for a variant instruction."""

    if instr.dest is None:
        raise TypeError(f"{instr.opcode.name} requires a destination")
    return instr.dest


def required_lhs(instr: MirInstr) -> MirOperand:
    """Return the required left operand for a variant instruction."""

    if instr.lhs is None:
        raise TypeError(f"{instr.opcode.name} requires a left operand")
    return instr.lhs


def mir_var_operand_value(operand: MirOperand | None) -> MirVar | None:
    """Return the MIR variable carried by the ``var`` operand."""

    if operand is None or operand.kind != "var":
        return None
    value = operand.value
    if not isinstance(value, MirVar):
        raise TypeError("variant var operand must carry MirVar")
    return value


def normalize_variant_type(hir_type: HirType) -> HirVariantType:
    """Canonicalize a variant-family HIR type into a variant type with a stable tag order."""

    if not isinstance(hir_type, (HirVariantType, HirUnionType)):
        raise TypeError(f"expected variant-family type, got {hir_type!r}")
    return normalize_variant_family_type(hir_type, lambda typ: typ)


def variant_members(hir_type: HirType) -> tuple[HirType, ...]:
    """Return the member sequence before variant-family normalization."""

    if not isinstance(hir_type, (HirVariantType, HirUnionType)):
        raise TypeError(f"expected variant-family type, got {hir_type!r}")
    return tuple(hir_type.members)


def variant_member_callable_storage_abis(
    abi: CallableStorageAbi | None,
) -> tuple[CallableStorageAbi | None, ...] | None:
    """Return the recursive callable storage ABI for each variant-family member."""

    if abi is None or abi.kind != "variant":
        return None
    return abi.children_for("variant")


def variant_member_callable_storage_abi(
    member_abis: tuple[CallableStorageAbi | None, ...] | None,
    index: int,
) -> CallableStorageAbi | None:
    """Return the callable storage ABI of the specified variant member."""

    if member_abis is None or index < 0 or index >= len(member_abis):
        return None
    return member_abis[index]


def normalize_variant_member_callable_storage_abis(
    members: tuple[HirType, ...],
    member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None,
) -> tuple[CallableStorageAbi | None, ...] | None:
    """Flatten nested variant ABIs into a normalized, deduplicated member order."""

    if member_callable_storage_abis is None:
        return None
    pending_abis = list(member_callable_storage_abis)
    normalized_abis: list[CallableStorageAbi | None] = []
    seen: set[CanonicalTypeKey] = set()

    def pop_abi_for(member: HirType) -> CallableStorageAbi | None:
        abi = pending_abis.pop(0) if pending_abis else None
        while (
            abi is not None
            and abi.kind == "variant"
            and not is_variant_family_type(member)
        ):
            children = list(variant_member_callable_storage_abis(abi) or ())
            abi = variant_member_callable_storage_abi(tuple(children), 0)
            pending_abis[0:0] = children[1:]
        return abi

    def add(member: HirType, abi: CallableStorageAbi | None) -> None:
        if isinstance(member, (HirVariantType, HirUnionType)):
            nested_abis = variant_member_callable_storage_abis(abi) or ()
            for index, nested in enumerate(member.members):
                add(
                    nested,
                    nested_abis[index] if index < len(nested_abis) else None,
                )
            return
        key = semantic_type_key(member)
        if key in seen:
            return
        seen.add(key)
        normalized_abis.append(abi)

    for member in members:
        add(member, pop_abi_for(member))
    return (
        tuple(normalized_abis)
        if any(abi is not None for abi in normalized_abis)
        else None
    )


def ir_value_type(value: ContainerIRValueLike) -> object:
    """Return the LLVM type handle of a backend IR value."""

    return value.type


def mir_var_hir_type(var: MirVar) -> HirType | None:
    """Return the HIR type carried by a MIR variable during codegen."""

    value = cast(object, var.type)
    return value if isinstance(value, HirType) else None


def tuple_child_cleanup_metadata(
    index: int,
    *,
    callable_storage_abi: CallableStorageAbi | None = None,
    elem_callable_abis: tuple[str | None, ...] | None = None,
    elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
    elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
    elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
) -> VariantInstructionMetadata:
    """Construct recursive cleanup metadata for the specified tuple member."""

    def at[T](values: tuple[T, ...] | None) -> T | None:
        return values[index] if values is not None and index < len(values) else None

    metadata = VariantInstructionMetadata()
    child_abi = (
        callable_storage_abi.child_at("tuple", index)
        if callable_storage_abi is not None
        else None
    )
    callable_abi = at(elem_callable_abis)
    list_elem_callable_abi = at(elem_list_elem_callable_abis)
    tuple_elem_callable_abis = at(elem_tuple_elem_callable_abis)
    dict_value_callable_abi = at(elem_dict_value_callable_abis)
    if child_abi is not None:
        metadata["callable_storage_abi"] = child_abi
    if callable_abi is not None:
        metadata["callable_abi"] = callable_abi
    if list_elem_callable_abi is not None:
        metadata["list_elem_callable_abi"] = list_elem_callable_abi
    if tuple_elem_callable_abis is not None:
        metadata["tuple_elem_callable_abis"] = tuple_elem_callable_abis
    if dict_value_callable_abi is not None:
        metadata["dict_value_callable_abi"] = dict_value_callable_abi
    return metadata


def bind_variant_storage_metadata(
    var: MirVar,
    value_type: HirType,
    metadata: VariantInstructionMetadata,
) -> None:
    """Bind callable storage metadata of a variant member to the target MIR variable."""

    binder = cast(
        Callable[[MirVar, HirType, dict[str, object]], None],
        callable_storage_meta.bind_storage_value_metadata_from_meta,
    )
    binder(var, value_type, cast(dict[str, object], cast(object, metadata)))


def bind_variant_tuple_metadata(
    var: MirVar,
    metadata: VariantInstructionMetadata,
) -> None:
    """Bind tuple callable storage metadata to the target MIR variable."""

    binder = cast(
        Callable[[MirVar, dict[str, object]], None],
        callable_storage_meta.bind_tuple_metadata_from_meta,
    )
    binder(var, cast(dict[str, object], cast(object, metadata)))
