"""Nested container signature metadata inference for expression helpers."""

from __future__ import annotations

__all__: list[str] = ["ExpressionContainerSignatureMetadataMixin"]

from cyc.hir.nodes import (
    HirDictType,
    HirListType,
    HirType,
)
from cyc.mir.expression_helper_host import ExpressionHelperHost


class ExpressionContainerSignatureMetadataMixin:
    """Encapsulate MIR helpers related to container_metadata."""

    def _dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        dict_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = (
            self._tuple_type_tuple_elem_callable_abis_for_clean_signature(
                dict_type.value
            )
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        value_list = self._canonical_type(dict_type.value)
        if isinstance(value_list, HirListType):
            return self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
                value_list
            )
        return None

    def _dict_value_tuple_dict_value_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        dict_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = (
            self._tuple_type_dict_value_callable_abis_for_clean_signature(
                dict_type.value
            )
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        value_list = self._canonical_type(dict_type.value)
        if isinstance(value_list, HirListType):
            return self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(
                value_list
            )
        return None
