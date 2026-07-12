"""Constructor expression lowering 的 callable_metadata 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.expression_constructors import (
    HirDictLiteral,
    HirDictType,
    HirListLiteral,
    HirListType,
    HirTupleLiteral,
    HirTupleType,
)

class _ConstructorExpressionLoweringCallableMetadata02:
    """封装 callable_metadata value 的构造与 metadata 传播。"""

    def _list_literal_elements_support_clean_tuple_tuple_elem_callable_abis(
        self,
        expr: HirListLiteral,
        list_type,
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
                    self._tuple_type_tuple_elem_callable_abis_for_clean_signature(inner_type),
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

    def _list_literal_elements_support_clean_tuple_dict_value_callable_abis(
        self,
        expr: HirListLiteral,
        list_type,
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
                    self._tuple_type_dict_value_callable_abis_for_clean_signature(inner_type),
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

    def _dict_literal_values_support_clean_tuple_callable_abis(
        self,
        expr: HirDictLiteral,
        dict_type,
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

    def _dict_literal_values_support_clean_tuple_list_elem_callable_abis(
        self,
        expr: HirDictLiteral,
        dict_type,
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
                    self._tuple_type_list_elem_callable_abis_for_clean_signature(value_type),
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

    def _dict_literal_values_support_clean_tuple_tuple_elem_callable_abis(
        self,
        expr: HirDictLiteral,
        dict_type,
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
                    self._tuple_type_tuple_elem_callable_abis_for_clean_signature(value_type),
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

    def _dict_literal_values_support_clean_tuple_dict_value_callable_abis(
        self,
        expr: HirDictLiteral,
        dict_type,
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
                    self._tuple_type_dict_value_callable_abis_for_clean_signature(value_type),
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
