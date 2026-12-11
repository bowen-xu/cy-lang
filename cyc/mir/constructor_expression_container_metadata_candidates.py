"""Model callable metadata candidates for list/dict literals."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.nodes import (
    HirDictLiteral,
    HirDictType,
    HirFuncType,
    HirListLiteral,
    HirListType,
)
from cyc.mir.constructor_expression_contract import (
    DictLiteralMetadata,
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

__all__: list[str] = ["ConstructorContainerMetadataCandidateMixin"]


class ConstructorContainerMetadataCandidateMixin(_ConstructorExpressionHostBase, ABC):
    """Build callable metadata candidates for list/dict literals."""

    @override
    def _reconcile_dict_literal_metadata(
        self: ConstructorExpressionHost,
        metadata: DictLiteralMetadata,
        entries: list[tuple[MirVar, MirVar]],
        dict_type: HirDictType,
    ) -> None:
        """Finalize consensus inference from the actual metadata of lowered values and revoke incompatible candidates."""

        values = [value for _, value in entries]
        if metadata.allows_direct_callable and (
            not values or all(value.callable_abi == "clean" for value in values)
        ):
            metadata.value_callable_abi = "clean"
        if metadata.value_tuple_element_callable_abis is None and values:
            metadata.value_tuple_element_callable_abis = shared_non_none_value(
                values,
                lambda value: value.tuple_elem_callable_abis,
            )
        if metadata.value_tuple_element_list_element_callable_abis is None and values:
            metadata.value_tuple_element_list_element_callable_abis = (
                shared_non_none_value(
                    values,
                    lambda value: value.tuple_elem_list_elem_callable_abis,
                )
            )
        if metadata.value_tuple_element_tuple_element_callable_abis is None and values:
            metadata.value_tuple_element_tuple_element_callable_abis = (
                shared_non_none_value(
                    values,
                    lambda value: value.tuple_elem_tuple_elem_callable_abis,
                )
            )
        if metadata.value_tuple_element_dict_value_callable_abis is None and values:
            metadata.value_tuple_element_dict_value_callable_abis = (
                shared_non_none_value(
                    values,
                    lambda value: value.tuple_elem_dict_value_callable_abis,
                )
            )
        if (
            metadata.value_list_element_callable_abi is not None
            and values
            and not all(
                self._value_matches_dict_value_list_callable_abi(
                    value,
                    dict_type.value,
                )
                for value in values
            )
        ):
            metadata.value_list_element_callable_abi = None

    @override
    def _build_list_literal_metadata(
        self: ConstructorExpressionHost,
        expr: HirListLiteral,
        list_type: HirListType,
        *,
        force_legacy_callable: bool,
    ) -> ListLiteralMetadata:
        """Build candidates from the static element type and prune them based on the actual literal shape."""

        metadata = ListLiteralMetadata(
            allows_direct_callable=(
                not force_legacy_callable
                and isinstance(self._canonical_type(list_type.inner), HirFuncType)
            ),
            element_list_element_callable_abi=(
                None
                if force_legacy_callable
                else self._list_elem_list_elem_callable_abi_for_clean_signature(
                    list_type
                )
            ),
            element_tuple_element_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_tuple_callable_abis_for_clean_signature(list_type)
            ),
            element_tuple_element_list_element_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(
                    list_type
                )
            ),
            element_tuple_element_tuple_element_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
                    list_type
                )
            ),
            element_tuple_element_dict_value_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(
                    list_type
                )
            ),
            element_dict_value_callable_abi=(
                None
                if force_legacy_callable
                else (
                    self._dict_value_callable_abi_for_clean_signature(list_type.inner)
                    if isinstance(self._canonical_type(list_type.inner), HirDictType)
                    else None
                )
            ),
            element_dict_value_list_element_callable_abi=(
                None
                if force_legacy_callable
                else self._list_elem_dict_value_callable_abi_for_clean_signature(
                    list_type
                )
            ),
            element_dict_value_tuple_element_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_dict_tuple_callable_abis_for_clean_signature(
                    list_type
                )
            ),
            element_dict_value_tuple_element_list_element_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(
                    list_type
                )
            ),
            element_dict_value_tuple_element_tuple_element_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(
                    list_type
                )
            ),
            element_dict_value_tuple_element_dict_value_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(
                    list_type
                )
            ),
        )
        if not expr.elements:
            return metadata

        inner_dict_type = self._canonical_type(list_type.inner)
        if (
            metadata.element_dict_value_tuple_element_list_element_callable_abis
            is not None
            and isinstance(inner_dict_type, HirDictType)
            and not all(
                isinstance(element, HirDictLiteral)
                and self._dict_literal_values_support_clean_tuple_list_elem_callable_abis(
                    element,
                    inner_dict_type,
                )
                for element in expr.elements
            )
        ):
            metadata.element_dict_value_tuple_element_list_element_callable_abis = None
        if (
            metadata.element_dict_value_tuple_element_tuple_element_callable_abis
            is not None
            and isinstance(inner_dict_type, HirDictType)
            and not all(
                isinstance(element, HirDictLiteral)
                and self._dict_literal_values_support_clean_tuple_tuple_elem_callable_abis(
                    element,
                    inner_dict_type,
                )
                for element in expr.elements
            )
        ):
            metadata.element_dict_value_tuple_element_tuple_element_callable_abis = None
        if (
            metadata.element_dict_value_tuple_element_dict_value_callable_abis
            is not None
            and isinstance(inner_dict_type, HirDictType)
            and not all(
                isinstance(element, HirDictLiteral)
                and self._dict_literal_values_support_clean_tuple_dict_value_callable_abis(
                    element,
                    inner_dict_type,
                )
                for element in expr.elements
            )
        ):
            metadata.element_dict_value_tuple_element_dict_value_callable_abis = None
        if (
            metadata.element_tuple_element_callable_abis is not None
            and not self._list_literal_elements_support_clean_tuple_callable_abis(
                expr,
                list_type,
            )
        ):
            metadata.element_tuple_element_callable_abis = None
        if (
            metadata.element_tuple_element_list_element_callable_abis is not None
            and not self._list_literal_elements_support_clean_tuple_list_elem_callable_abis(
                expr,
                list_type,
            )
        ):
            metadata.element_tuple_element_list_element_callable_abis = None
        if (
            metadata.element_tuple_element_tuple_element_callable_abis is not None
            and not self._list_literal_elements_support_clean_tuple_tuple_elem_callable_abis(
                expr,
                list_type,
            )
        ):
            metadata.element_tuple_element_tuple_element_callable_abis = None
        if (
            metadata.element_tuple_element_dict_value_callable_abis is not None
            and not self._list_literal_elements_support_clean_tuple_dict_value_callable_abis(
                expr,
                list_type,
            )
        ):
            metadata.element_tuple_element_dict_value_callable_abis = None
        return metadata
