"""Define narrow IR and MIR contracts used by zero-cost EH codegen."""

from __future__ import annotations

from typing import Protocol, cast

from cyc.hir.nodes import HirType
from cyc.mir.ir import MirOperand, MirVar

__all__: list[str] = [
    "EHIRLandingPadLike",
    "EHIRSwitchLike",
    "EHIRValueLike",
    "constant_callee_name",
    "ir_pointer_pointee",
    "ir_value_type",
    "mir_var_type",
]


class EHIRValueLike(Protocol):
    """Declare the minimal backend value interface consumed by EH emitters."""

    type: object
    name: str


class EHIRSwitchLike(Protocol):
    """Declare case registration capability for a catch dispatch switch."""

    def add_case(self, value: object, block: object) -> None:
        """Register an exact type-id branch."""

        ...


class EHIRLandingPadLike(EHIRValueLike, Protocol):
    """Declare clause registration capability for a landingpad instruction."""

    def add_clause(self, clause: object) -> None:
        """Register a runtime catch clause."""

        ...


class _EHIRPointerTypeLike(Protocol):
    """Declare a backend pointer type with explicit pointee metadata."""

    pointee: object


def ir_value_type(value: object) -> object:
    """Return the type of a value verified as an IR value by backend capability."""

    return cast(EHIRValueLike, value).type


def ir_pointer_pointee(typ: object) -> object:
    """Read required pointee metadata for an invoke function pointer.

    Clean callables return the function type directly via the ABI attachment; only
    plain function pointers cross this boundary, so an opaque pointer missing
    metadata must fail explicitly.
    """

    try:
        return cast(_EHIRPointerTypeLike, typ).pointee
    except AttributeError as error:
        raise TypeError("invoke function pointer requires pointee metadata") from error


def mir_var_type(variable: MirVar) -> HirType | None:
    """Narrow a MIR compatibility type field to an HIR type."""

    value = variable.type
    return value if isinstance(value, HirType) else None


def constant_callee_name(operand: MirOperand) -> str:
    """Return the validated symbol name from an invoke const operand."""

    value = operand.value
    if isinstance(value, str):
        return value
    raise TypeError("constant invoke callee requires a symbol name")
