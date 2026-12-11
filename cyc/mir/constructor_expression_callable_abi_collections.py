"""Recursive list/dict callable ABI resolution for constructor expressions."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.nodes import (
    HirDictLiteral,
    HirDictType,
    HirListLiteral,
    HirListType,
    HirTupleLiteral,
    HirTupleType,
    HirType,
)
from cyc.mir.constructor_expression_host import ConstructorExpressionHost

if TYPE_CHECKING:
    _ConstructorExpressionHostBase = ConstructorExpressionHost
else:
    class _ConstructorExpressionHostBase:
        pass

__all__: list[str] = ["ConstructorCallableAbiCollectionMixin"]


class ConstructorCallableAbiCollectionMixin(_ConstructorExpressionHostBase, ABC):
    """Resolve recursive tuple callable ABI for list/dict literals."""

    @override
    def _list_literal_elements_support_clean_tuple_tuple_elem_callable_abis(
        self: ConstructorExpressionHost,
        expr: HirListLiteral,
        list_type: HirType | None,
    ) -> bool:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return False
        inner_type = self._canonical_type(list_type.inner)
        if isinstance(inner_type, HirTupleType):
            return all(
                isinstance(element, HirTupleLiteral)
                and self._tuple_literal_supports_clean_tuple_elem_callable_abis(
                    element,
                    inner_type,
                    self._tuple_type_tuple_elem_callable_abis_for_clean_signature(
                        inner_type
                    ),
                )
                for element in expr.elements
            )
        if isinstance(inner_type, HirListType):
            return all(
                isinstance(element, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_tuple_elem_callable_abis(
                    element,
                    inner_type,
                )
                for element in expr.elements
            )
        return False

    @override
    def _list_literal_elements_support_clean_tuple_dict_value_callable_abis(
        self: ConstructorExpressionHost,
        expr: HirListLiteral,
        list_type: HirType | None,
    ) -> bool:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return False
        inner_type = self._canonical_type(list_type.inner)
        if isinstance(inner_type, HirTupleType):
            return all(
                isinstance(element, HirTupleLiteral)
                and self._tuple_literal_supports_clean_dict_value_callable_abis(
                    element,
                    inner_type,
                    self._tuple_type_dict_value_callable_abis_for_clean_signature(
                        inner_type
                    ),
                )
                for element in expr.elements
            )
        if isinstance(inner_type, HirListType):
            return all(
                isinstance(element, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_dict_value_callable_abis(
                    element,
                    inner_type,
                )
                for element in expr.elements
            )
        return False

    @override
    def _dict_literal_values_support_clean_tuple_callable_abis(
        self: ConstructorExpressionHost,
        expr: HirDictLiteral,
        dict_type: HirType | None,
    ) -> bool:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return False
        value_type = self._canonical_type(dict_type.value)
        if isinstance(value_type, HirTupleType):
            return all(
                isinstance(value, HirTupleLiteral)
                and self._tuple_literal_supports_clean_callable_abis(
                    value,
                    value_type,
                    self._tuple_type_callable_abis_for_clean_signature(value_type),
                )
                for _, value in expr.entries
            )
        if isinstance(value_type, HirListType):
            return all(
                isinstance(value, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_callable_abis(
                    value,
                    value_type,
                )
                for _, value in expr.entries
            )
        return False

    @override
    def _dict_literal_values_support_clean_tuple_list_elem_callable_abis(
        self: ConstructorExpressionHost,
        expr: HirDictLiteral,
        dict_type: HirType | None,
    ) -> bool:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return False
        value_type = self._canonical_type(dict_type.value)
        if isinstance(value_type, HirTupleType):
            return all(
                isinstance(value, HirTupleLiteral)
                and self._tuple_literal_supports_clean_list_elem_callable_abis(
                    value,
                    value_type,
                    self._tuple_type_list_elem_callable_abis_for_clean_signature(
                        value_type
                    ),
                )
                for _, value in expr.entries
            )
        if isinstance(value_type, HirListType):
            return all(
                isinstance(value, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_list_elem_callable_abis(
                    value,
                    value_type,
                )
                for _, value in expr.entries
            )
        return False

    @override
    def _dict_literal_values_support_clean_tuple_tuple_elem_callable_abis(
        self: ConstructorExpressionHost,
        expr: HirDictLiteral,
        dict_type: HirType | None,
    ) -> bool:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return False
        value_type = self._canonical_type(dict_type.value)
        if isinstance(value_type, HirTupleType):
            return all(
                isinstance(value, HirTupleLiteral)
                and self._tuple_literal_supports_clean_tuple_elem_callable_abis(
                    value,
                    value_type,
                    self._tuple_type_tuple_elem_callable_abis_for_clean_signature(
                        value_type
                    ),
                )
                for _, value in expr.entries
            )
        if isinstance(value_type, HirListType):
            return all(
                isinstance(value, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_tuple_elem_callable_abis(
                    value,
                    value_type,
                )
                for _, value in expr.entries
            )
        return False

    @override
    def _dict_literal_values_support_clean_tuple_dict_value_callable_abis(
        self: ConstructorExpressionHost,
        expr: HirDictLiteral,
        dict_type: HirType | None,
    ) -> bool:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return False
        value_type = self._canonical_type(dict_type.value)
        if isinstance(value_type, HirTupleType):
            return all(
                isinstance(value, HirTupleLiteral)
                and self._tuple_literal_supports_clean_dict_value_callable_abis(
                    value,
                    value_type,
                    self._tuple_type_dict_value_callable_abis_for_clean_signature(
                        value_type
                    ),
                )
                for _, value in expr.entries
            )
        if isinstance(value_type, HirListType):
            return all(
                isinstance(value, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_dict_value_callable_abis(
                    value,
                    value_type,
                )
                for _, value in expr.entries
            )
        return False
