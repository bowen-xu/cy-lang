"""Consensus convergence for list literal callable metadata."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.nodes import HirListType
from cyc.mir.constructor_expression_contract import (
    ListLiteralMetadata,
    shared_non_none_value,
)
from cyc.mir.constructor_expression_host import ConstructorExpressionHost
from cyc.mir.ir import MirVar

if TYPE_CHECKING:
    _ConstructorExpressionHostBase = ConstructorExpressionHost
else:
    class _ConstructorExpressionHostBase:
        pass

__all__: list[str] = ["ConstructorContainerMetadataConsensusMixin"]


class ConstructorContainerMetadataConsensusMixin(_ConstructorExpressionHostBase, ABC):
    """Converge list literal callable metadata using actual MIR values."""

    @override
    def _reconcile_list_literal_metadata(
        self: ConstructorExpressionHost,
        metadata: ListLiteralMetadata,
        values: list[MirVar],
        list_type: HirListType,
    ) -> None:
        """Finalize consensus inference from the actual metadata of lowered elements and revoke incompatible candidates."""

        if metadata.allows_direct_callable and (
            not values or all(value.callable_abi == "clean" for value in values)
        ):
            metadata.element_callable_abi = "clean"
        if metadata.element_tuple_element_callable_abis is None and values:
            metadata.element_tuple_element_callable_abis = shared_non_none_value(
                values,
                lambda value: value.tuple_elem_callable_abis,
            )
        if metadata.element_tuple_element_list_element_callable_abis is None and values:
            metadata.element_tuple_element_list_element_callable_abis = (
                shared_non_none_value(
                    values,
                    lambda value: value.tuple_elem_list_elem_callable_abis,
                )
            )
        if (
            metadata.element_tuple_element_tuple_element_callable_abis is None
            and values
        ):
            metadata.element_tuple_element_tuple_element_callable_abis = (
                shared_non_none_value(
                    values,
                    lambda value: value.tuple_elem_tuple_elem_callable_abis,
                )
            )
        if metadata.element_tuple_element_dict_value_callable_abis is None and values:
            metadata.element_tuple_element_dict_value_callable_abis = (
                shared_non_none_value(
                    values,
                    lambda value: value.tuple_elem_dict_value_callable_abis,
                )
            )
        if (
            metadata.element_list_element_callable_abi is not None
            and values
            and not all(
                self._list_value_matches_elem_list_callable_abi(value, list_type.inner)
                for value in values
            )
        ):
            metadata.element_list_element_callable_abi = None
        if (
            metadata.element_dict_value_callable_abi is not None
            and values
            and not all(value.dict_value_callable_abi == "clean" for value in values)
        ):
            metadata.element_dict_value_callable_abi = None
        if (
            metadata.element_dict_value_list_element_callable_abi is not None
            and values
            and not all(
                self._value_matches_dict_value_list_callable_abi(value, list_type.inner)
                for value in values
            )
        ):
            metadata.element_dict_value_list_element_callable_abi = None
        tuple_candidate = metadata.element_dict_value_tuple_element_callable_abis
        if (
            tuple_candidate is not None
            and values
            and not all(
                value.dict_value_tuple_elem_callable_abis == tuple_candidate
                for value in values
            )
        ):
            metadata.element_dict_value_tuple_element_callable_abis = None
        list_candidate = (
            metadata.element_dict_value_tuple_element_list_element_callable_abis
        )
        if (
            list_candidate is not None
            and values
            and not all(
                value.dict_value_tuple_elem_list_elem_callable_abis == list_candidate
                for value in values
            )
        ):
            metadata.element_dict_value_tuple_element_list_element_callable_abis = None
        nested_candidate = (
            metadata.element_dict_value_tuple_element_tuple_element_callable_abis
        )
        if (
            nested_candidate is not None
            and values
            and not all(
                value.dict_value_tuple_elem_tuple_elem_callable_abis == nested_candidate
                for value in values
            )
        ):
            metadata.element_dict_value_tuple_element_tuple_element_callable_abis = None
        dict_candidate = (
            metadata.element_dict_value_tuple_element_dict_value_callable_abis
        )
        if (
            dict_candidate is not None
            and values
            and not all(
                value.dict_value_tuple_elem_dict_value_callable_abis == dict_candidate
                for value in values
            )
        ):
            metadata.element_dict_value_tuple_element_dict_value_callable_abis = None
