"""Constructor expression lowering 的 list_dict 职责分片 3。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.expression_constructors import (
    HirListType,
    MirVar,
    _ListLiteralMetadata,
    _shared_non_none_attribute,
)

class _ConstructorExpressionLoweringListDict03:
    """封装 list_dict value 的构造与 metadata 传播。"""

    def _reconcile_list_literal_metadata(
        self,
        metadata: _ListLiteralMetadata,
        values: list[MirVar],
        list_type: HirListType,
    ) -> None:
        """用已降低 element 的实际 metadata 完成共识推导并撤销不兼容候选。"""

        if metadata.allows_direct_callable and (
            not values
            or all(getattr(value, "callable_abi", None) == "clean" for value in values)
        ):
            metadata.element_callable_abi = "clean"
        if metadata.element_tuple_element_callable_abis is None and values:
            metadata.element_tuple_element_callable_abis = _shared_non_none_attribute(
                values,
                "tuple_elem_callable_abis",
            )
        if metadata.element_tuple_element_list_element_callable_abis is None and values:
            metadata.element_tuple_element_list_element_callable_abis = (
                _shared_non_none_attribute(
                    values,
                    "tuple_elem_list_elem_callable_abis",
                )
            )
        if metadata.element_tuple_element_tuple_element_callable_abis is None and values:
            metadata.element_tuple_element_tuple_element_callable_abis = (
                _shared_non_none_attribute(
                    values,
                    "tuple_elem_tuple_elem_callable_abis",
                )
            )
        if metadata.element_tuple_element_dict_value_callable_abis is None and values:
            metadata.element_tuple_element_dict_value_callable_abis = (
                _shared_non_none_attribute(
                    values,
                    "tuple_elem_dict_value_callable_abis",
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
            and not all(
                getattr(value, "dict_value_callable_abi", None) == "clean"
                for value in values
            )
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
        nested_tuple_fields = (
            (
                "element_dict_value_tuple_element_callable_abis",
                "dict_value_tuple_elem_callable_abis",
            ),
            (
                "element_dict_value_tuple_element_list_element_callable_abis",
                "dict_value_tuple_elem_list_elem_callable_abis",
            ),
            (
                "element_dict_value_tuple_element_tuple_element_callable_abis",
                "dict_value_tuple_elem_tuple_elem_callable_abis",
            ),
            (
                "element_dict_value_tuple_element_dict_value_callable_abis",
                "dict_value_tuple_elem_dict_value_callable_abis",
            ),
        )
        for metadata_field, value_attribute in nested_tuple_fields:
            candidate = getattr(metadata, metadata_field)
            if candidate is not None and values and not all(
                getattr(value, value_attribute, None) == candidate for value in values
            ):
                setattr(metadata, metadata_field, None)
