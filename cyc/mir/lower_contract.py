"""Strongly typed return and finally contracts shared across the MIR lowering composition root."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

from cyc.hir.nodes import HirStatement, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.eh import MirEHRegion
from cyc.mir.ir import MirFunction

__all__: list[str] = [
    "FinallyBody",
    "FinallyFrame",
    "ReturnCopyPayload",
    "VariantReturnCopyPayload",
    "mir_function_return_callable_storage_abi",
    "mir_function_return_type",
    "required_mir_function_return_type",
]


FinallyBody = Sequence[HirStatement]


@dataclass(frozen=True, slots=True)
class FinallyFrame:
    """Record an active finally body and its optional zero-cost unwind region."""

    body: FinallyBody
    eh_region: MirEHRegion | None = None


@dataclass(frozen=True, slots=True)
class ReturnCopyPayload:
    """Describe return copy metadata for a callable, array, or tuple."""

    value_type: HirType
    callable_storage_abi: CallableStorageAbi | None

    def as_metadata(self) -> dict[str, object]:
        """Generate the metadata dictionary consumed by the MIR/codegen boundary.

        Returns:
            Dictionary containing the return type and recursive callable ABI.
        """

        return {
            "type": self.value_type,
            "callable_storage_abi": self.callable_storage_abi,
        }


@dataclass(frozen=True, slots=True)
class VariantReturnCopyPayload:
    """Describe the type and recursive callable metadata required for variant return copying."""

    variant_type: HirType
    callable_storage_abi: CallableStorageAbi | None

    def as_metadata(self) -> dict[str, object]:
        """Build the metadata dictionary consumed by the VARIANT_COPY instruction.

        Returns:
            Dictionary containing the variant type and recursive callable ABI.
        """

        return {
            "variant_type": self.variant_type,
            "callable_storage_abi": self.callable_storage_abi,
        }


def required_mir_function_return_type(function: MirFunction) -> HirType:
    """Return the resolved HIR return type of the function.

    Args:
        function: MIR function currently being lowered.

    Returns:
        Semantically resolved HIR return type.

    Raises:
        TypeError: If the MIR function does not carry a valid HIR return type.
    """

    value = mir_function_return_type(function)
    if value is not None:
        return value
    raise TypeError(f"{function.name}: MIR return type must be a resolved HIR type")


def mir_function_return_type(function: MirFunction) -> HirType | None:
    """Read the optional HIR return type of the function.

    Args:
        function: MIR function currently being lowered.

    Returns:
        Resolved HIR return type, or ``None`` if no explicit return type has been inferred.

    Raises:
        TypeError: If a non-null return type is not an HIR type.
    """

    value = cast(object, function.return_type)
    if value is None or isinstance(value, HirType):
        return value
    raise TypeError(f"{function.name}: MIR return type must be a HIR type or None")


def mir_function_return_callable_storage_abi(
    function: MirFunction,
) -> CallableStorageAbi | None:
    """Read and validate the recursive callable storage ABI for the function return value.

    Args:
        function: MIR function carrying return ABI metadata.

    Returns:
        Recursive callable storage ABI, or ``None`` if no clean callable is present.

    Raises:
        TypeError: If the metadata is not an authoritative ``CallableStorageAbi`` model.
    """

    value = cast(object, function.return_callable_storage_abi)
    if value is None or isinstance(value, CallableStorageAbi):
        return value
    raise TypeError(f"{function.name}: invalid return callable storage ABI")
