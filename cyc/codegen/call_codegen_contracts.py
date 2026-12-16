"""Define parameters, closure capture metadata, and basic type contracts for call lowering."""

from __future__ import annotations

from dataclasses import dataclass
from typing import NoReturn, Protocol, cast, runtime_checkable

from cyc.grounding.grounded import GroundedFunction, is_supported_inline_primitive
from cyc.hir.nodes import (
    HirArrayType,
    HirFunction,
    HirFuncType,
    HirPrimitiveType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.statement_nodes import HirVarDecl
from cyc.hir.type_normalization import (
    is_variant_family_type,
    normalize_variant_family_type,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = [
    "CallArgument",
    "CallableStorageAbi",
    "CaptureCallableMetadata",
    "ClosureCaptureMetadata",
    "GroundedFunction",
    "GroundingRegistryLike",
    "HirArrayType",
    "HirFuncType",
    "HirFunction",
    "HirPrimitiveType",
    "HirRefType",
    "HirTupleType",
    "HirType",
    "HirUnionType",
    "HirUnresolvedType",
    "HirVariantType",
    "MirInstr",
    "MirOperand",
    "MirVar",
    "Opcode",
    "PrimitiveKind",
    "abi_identity_hash",
    "call_instruction_arguments",
    "call_target_name",
    "clean_callable_storage_abi_for_type",
    "instruction_callable_type",
    "is_supported_inline_primitive",
    "is_variant_family_type",
    "mir_var_hir_type",
    "normalize_variant_family_type",
    "operand_hir_type",
    "operand_value",
    "reject_legacy_callable_value_generation",
    "required_destination",
    "required_lhs",
    "required_rhs",
    "resolved_capture_type",
    "tuple_child_capture_metadata",
]

type CallArgument = MirOperand | MirVar | HirFunction | GroundedFunction | str | bytes


def reject_legacy_callable_value_generation(context: str) -> NoReturn:
    """Reject regenerating the removed legacy callable value ABI during codegen."""

    message = (
        f"legacy callable value generation is disabled for {context}; "
        + "migrate the destination/storage to clean callable ABI before codegen"
    )
    raise TypeError(message)


@runtime_checkable
class _NamedCallTarget(Protocol):
    """Declare named targets allowed on a CALL instruction."""

    name: str


class GroundingRegistryLike(Protocol):
    """Declare the minimal grounding registry interface consumed by call dispatch."""

    def function(self, name: str) -> GroundedFunction | None:
        """Return the grounded function for a language-level name."""

        ...


@dataclass(frozen=True, slots=True)
class CaptureCallableMetadata:
    """Hold callable lifecycle metadata for a capture/tuple child."""

    callable_storage_abi: CallableStorageAbi | None = None
    callable_abi: str | None = None


@dataclass(frozen=True, slots=True)
class ClosureCaptureMetadata:
    """Hold the recursive callable ABI for all captures of a closure."""

    callable_abis: tuple[str | None, ...] = ()
    callable_storage_abis: tuple[CallableStorageAbi | None, ...] = ()


def call_instruction_arguments(instr: MirInstr) -> list[CallArgument]:
    """Resolve the strongly typed argument list of a CALL instruction."""

    if instr.rhs is None:
        return []
    raw_arguments = instr.rhs.value
    if not isinstance(raw_arguments, list):
        return []
    arguments: list[CallArgument] = []
    for raw_argument in cast(list[object], raw_arguments):
        if isinstance(
            raw_argument,
            (MirOperand, MirVar, HirFunction, GroundedFunction, str, bytes),
        ):
            arguments.append(raw_argument)
            continue
        raise TypeError(f"unsupported CALL argument metadata: {raw_argument!r}")
    return arguments


def call_target_name(instr: MirInstr) -> str:
    """Resolve the direct target name of a CALL instruction."""

    lhs = required_lhs(instr)
    if lhs.kind == "var":
        return "__indirect_function"
    target = lhs.value
    if isinstance(target, str):
        return target
    if isinstance(target, _NamedCallTarget) and target.name:
        return target.name
    raise NameError(f"Cannot resolve callee for CALL instruction: {instr}")


def mir_var_hir_type(var: MirVar) -> HirType | None:
    """Return the HIR type carried by a MIR variable during codegen."""

    value = cast(object, var.type)
    return value if isinstance(value, HirType) else None


def operand_hir_type(operand: MirOperand) -> HirType | None:
    """Return the HIR type carried by a MIR operand during lowering."""

    value = cast(object, operand.type)
    return value if isinstance(value, HirType) else None


def operand_value(operand: MirOperand) -> object:
    """Narrow the compatibility field of a MIR operand to a static object boundary."""

    return operand.value


def resolved_capture_type(captured: HirVarDecl) -> HirType:
    """Return the semantically analyzed closure capture type."""

    hir_type = captured.type_annotation or captured.resolved_type
    if hir_type is None:
        raise TypeError(f"closure capture {captured.name!r} has no resolved type")
    return hir_type


def instruction_callable_type(instr: MirInstr) -> HirFuncType | None:
    """Read the explicit callable type carried by a callable lifecycle instruction."""

    if instr.rhs is not None:
        raw_metadata = instr.rhs.value
        if isinstance(raw_metadata, dict):
            metadata = cast(dict[object, object], raw_metadata)
            metadata_type = metadata.get("type")
            if isinstance(metadata_type, HirFuncType):
                return metadata_type
    if instr.lhs is None:
        return None
    operand_type = cast(object, instr.lhs.type)
    return operand_type if isinstance(operand_type, HirFuncType) else None


def required_destination(instr: MirInstr) -> MirVar:
    """Return the required destination MIR variable of a call instruction."""

    if instr.dest is None:
        raise TypeError(f"{instr.opcode.name} requires a destination")
    return instr.dest


def required_lhs(instr: MirInstr) -> MirOperand:
    """Return the required left operand of a lowering instruction."""

    if instr.lhs is None:
        raise TypeError(f"{instr.opcode.name} requires a left operand")
    return instr.lhs


def required_rhs(instr: MirInstr) -> MirOperand:
    """Return the required right operand of a lowering instruction."""

    if instr.rhs is None:
        raise TypeError(f"{instr.opcode.name} requires a right operand")
    return instr.rhs


def tuple_child_capture_metadata(
    index: int,
    *,
    callable_storage_abi: CallableStorageAbi | None = None,
) -> CaptureCallableMetadata:
    """Project recursive lifecycle metadata for a tuple capture child."""

    child_abi = (
        callable_storage_abi.child_at("tuple", index)
        if callable_storage_abi is not None
        else None
    )
    return CaptureCallableMetadata(
        callable_storage_abi=child_abi,
        callable_abi=(
            "clean" if child_abi is not None and child_abi.kind == "callable" else None
        ),
    )
