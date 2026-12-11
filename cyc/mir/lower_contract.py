"""Strongly typed return and finally contracts shared across the MIR lowering composition root."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from cyc.hir.nodes import HirStatement, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirFunction

__all__: list[str] = [
    "FinallyBody",
    "FinallyFrame",
    "ReturnCopyPayload",
    "TupleReturnCallableMetadata",
    "VariantReturnCopyPayload",
    "mir_function_return_callable_storage_abi",
    "mir_function_return_type",
    "required_mir_function_return_type",
]


FinallyBody = Sequence[HirStatement]


@dataclass(frozen=True, slots=True)
class FinallyFrame:
    """Record an active finally body."""

    body: FinallyBody


@dataclass(frozen=True, slots=True)
class ReturnCopyPayload:
    """Describe return copy metadata for a callable, container, array, or tuple."""

    value_type: HirType
    callable_storage_abi: CallableStorageAbi | None
    callable_metadata: Mapping[str, object]

    def as_metadata(self) -> dict[str, object]:
        """Generate the fixed-field dictionary consumed by the existing MIR/codegen boundary.

        Returns:
            Dictionary containing the return type, recursive callable ABI, and compatibility projection fields.
        """

        return {
            "type": self.value_type,
            **self.callable_metadata,
            "callable_storage_abi": self.callable_storage_abi,
        }


@dataclass(frozen=True, slots=True)
class TupleReturnCallableMetadata:
    """Store exact types for fixed-depth compatibility fields of a tuple return value."""

    direct_elements: tuple[str | None, ...] | None
    list_elements: tuple[str | None, ...] | None
    tuple_elements: tuple[tuple[str | None, ...] | None, ...] | None
    dict_values: tuple[str | None, ...] | None

    @classmethod
    def from_sources(
        cls,
        value_direct_elements: tuple[str | None, ...] | None,
        function_direct_elements: tuple[str | None, ...] | None,
        projected_fields: Mapping[str, object],
        *,
        value_list_elements: tuple[str | None, ...] | None,
        value_tuple_elements: tuple[tuple[str | None, ...] | None, ...] | None,
        value_dict_values: tuple[str | None, ...] | None,
    ) -> TupleReturnCallableMetadata:
        """Merge MIR value, function ABI, and recursive ABI projections.

        Args:
            value_direct_elements: Direct callable ABI already carried by the value.
            function_direct_elements: Direct callable ABI declared by the function signature.
            projected_fields: Compatibility fields produced by the recursive callable ABI.
            value_list_elements: Tuple-list ABI already carried by the value.
            value_tuple_elements: Tuple-tuple ABI already carried by the value.
            value_dict_values: Tuple-dict ABI already carried by the value.

        Returns:
            Validated metadata merged according to precedence.
        """

        direct_elements = value_direct_elements or function_direct_elements
        if direct_elements is None:
            direct_elements = _optional_string_tuple(
                projected_fields.get("tuple_elem_callable_abis")
            )
        return cls(
            direct_elements=direct_elements,
            list_elements=value_list_elements
            or _optional_string_tuple(
                projected_fields.get("tuple_elem_list_elem_callable_abis")
            ),
            tuple_elements=value_tuple_elements
            or _optional_nested_string_tuple(
                projected_fields.get("tuple_elem_tuple_elem_callable_abis")
            ),
            dict_values=value_dict_values
            or _optional_string_tuple(
                projected_fields.get("tuple_elem_dict_value_callable_abis")
            ),
        )

    def as_metadata(self) -> dict[str, object]:
        """Build the fixed-field dictionary consumed by the TUPLE_COPY instruction.

        Returns:
            Four categories of tuple callable ABI compatibility fields.
        """

        return {
            "tuple_elem_callable_abis": self.direct_elements,
            "tuple_elem_list_elem_callable_abis": self.list_elements,
            "tuple_elem_tuple_elem_callable_abis": self.tuple_elements,
            "tuple_elem_dict_value_callable_abis": self.dict_values,
        }


@dataclass(frozen=True, slots=True)
class VariantReturnCopyPayload:
    """Describe the type and recursive callable metadata required for variant return copying."""

    variant_type: HirType
    callable_storage_abi: CallableStorageAbi | None
    callable_metadata: Mapping[str, object]

    def as_metadata(self) -> dict[str, object]:
        """Build the fixed-field dictionary consumed by the VARIANT_COPY instruction.

        Returns:
            Dictionary containing the variant type, recursive callable ABI, and compatibility projection fields.
        """

        return {
            "variant_type": self.variant_type,
            "callable_storage_abi": self.callable_storage_abi,
            **self.callable_metadata,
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


def _optional_string_tuple(value: object | None) -> tuple[str | None, ...] | None:
    """Validate a fixed-depth tuple of callable ABI strings."""

    if value is None:
        return None
    if isinstance(value, tuple):
        items = cast(tuple[object, ...], value)
        if all(item is None or isinstance(item, str) for item in items):
            return cast(tuple[str | None, ...], items)
    raise TypeError("tuple return callable metadata must contain strings or None")


def _optional_nested_string_tuple(
    value: object | None,
) -> tuple[tuple[str | None, ...] | None, ...] | None:
    """Validate callable ABI fields for tuples nested inside tuple elements."""

    if value is None:
        return None
    if isinstance(value, tuple):
        items = cast(tuple[object, ...], value)
        has_valid_shape = all(
            item is None or _is_optional_string_tuple(item) for item in items
        )
        if has_valid_shape:
            return cast(tuple[tuple[str | None, ...] | None, ...], items)
    raise TypeError("nested tuple return callable metadata has an invalid shape")


def _is_optional_string_tuple(value: object) -> bool:
    """Report whether a value is a tuple containing only strings or ``None``."""

    if not isinstance(value, tuple):
        return False
    items = cast(tuple[object, ...], value)
    return all(item is None or isinstance(item, str) for item in items)
