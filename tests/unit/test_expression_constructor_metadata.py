"""MIR constructor metadata 共识计算测试。"""

import unittest
from types import SimpleNamespace

from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_constructors import (
    _DictLiteralMetadata,
    _ListLiteralMetadata,
    _shared_non_none_attribute,
)


class ExpressionConstructorMetadataTests(unittest.TestCase):
    def _dict_metadata(
        self,
        *,
        value_list_element_callable_abi: str | None = None,
        value_tuple_element_callable_abis: object | None = None,
    ) -> _DictLiteralMetadata:
        return _DictLiteralMetadata(
            allows_direct_callable=False,
            value_list_element_callable_abi=value_list_element_callable_abi,
            value_tuple_element_callable_abis=value_tuple_element_callable_abis,
            value_tuple_element_list_element_callable_abis=None,
            value_tuple_element_tuple_element_callable_abis=None,
            value_tuple_element_dict_value_callable_abis=None,
        )

    def _list_metadata(
        self,
        *,
        element_list_element_callable_abi: str | None = None,
        element_tuple_element_callable_abis: object | None = None,
    ) -> _ListLiteralMetadata:
        return _ListLiteralMetadata(
            allows_direct_callable=False,
            element_list_element_callable_abi=element_list_element_callable_abi,
            element_tuple_element_callable_abis=element_tuple_element_callable_abis,
            element_tuple_element_list_element_callable_abis=None,
            element_tuple_element_tuple_element_callable_abis=None,
            element_tuple_element_dict_value_callable_abis=None,
            element_dict_value_callable_abi=None,
            element_dict_value_list_element_callable_abi=None,
            element_dict_value_tuple_element_callable_abis=None,
            element_dict_value_tuple_element_list_element_callable_abis=None,
            element_dict_value_tuple_element_tuple_element_callable_abis=None,
            element_dict_value_tuple_element_dict_value_callable_abis=None,
        )

    def test_empty_values_have_no_shared_metadata(self) -> None:
        self.assertIsNone(_shared_non_none_attribute([], "tuple_abis"))

    def test_missing_first_metadata_is_not_inferred_from_later_values(self) -> None:
        values = [SimpleNamespace(), SimpleNamespace(tuple_abis=("clean",))]

        self.assertIsNone(_shared_non_none_attribute(values, "tuple_abis"))

    def test_equal_non_none_metadata_is_returned_for_one_shot_iterable(self) -> None:
        values = (
            value
            for value in (
                SimpleNamespace(tuple_abis=("clean", None)),
                SimpleNamespace(tuple_abis=("clean", None)),
            )
        )

        self.assertEqual(
            _shared_non_none_attribute(values, "tuple_abis"),
            ("clean", None),
        )

    def test_different_metadata_has_no_consensus(self) -> None:
        values = [
            SimpleNamespace(tuple_abis=("clean",)),
            SimpleNamespace(tuple_abis=(None,)),
        ]

        self.assertIsNone(_shared_non_none_attribute(values, "tuple_abis"))

    def test_dict_metadata_accepts_storage_or_nested_clean_candidate(self) -> None:
        empty = self._dict_metadata()
        nested = self._dict_metadata(value_tuple_element_callable_abis=("clean",))

        self.assertFalse(empty.allows_clean_lowering(None))
        self.assertTrue(nested.allows_clean_lowering(None))
        self.assertTrue(
            empty.allows_clean_lowering(CallableStorageAbi.callable())
        )

    def test_dict_metadata_preserves_legacy_field_names(self) -> None:
        metadata = self._dict_metadata(
            value_list_element_callable_abi="clean",
            value_tuple_element_callable_abis=("clean", None),
        )
        metadata.value_callable_abi = "clean"

        fields = metadata.as_legacy_fields()

        self.assertEqual(fields["value_callable_abi"], "clean")
        self.assertEqual(fields["value_list_elem_callable_abi"], "clean")
        self.assertEqual(
            fields["value_tuple_elem_callable_abis"],
            ("clean", None),
        )

    def test_list_metadata_accepts_nested_clean_candidate(self) -> None:
        empty = self._list_metadata()
        nested = self._list_metadata(element_tuple_element_callable_abis=("clean",))

        self.assertFalse(empty.allows_clean_lowering(None))
        self.assertTrue(nested.allows_clean_lowering(None))

    def test_list_metadata_preserves_legacy_field_names(self) -> None:
        metadata = self._list_metadata(
            element_list_element_callable_abi="clean",
            element_tuple_element_callable_abis=("clean", None),
        )
        metadata.element_callable_abi = "clean"

        fields = metadata.as_legacy_fields()

        self.assertEqual(fields["elem_callable_abi"], "clean")
        self.assertEqual(fields["elem_list_elem_callable_abi"], "clean")
        self.assertEqual(
            fields["elem_tuple_elem_callable_abis"],
            ("clean", None),
        )


if __name__ == "__main__":
    unittest.main()
