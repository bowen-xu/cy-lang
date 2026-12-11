"""Tests for MIR constructor metadata consensus computation."""

import unittest

from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.constructor_expression_contract import (
    DictLiteralMetadata,
    ListLiteralMetadata,
    shared_non_none_value,
)
from cyc.mir.expression_helper_contract import OptionalCallableAbis
from cyc.mir.ir import MirVar


class ExpressionConstructorMetadataTests(unittest.TestCase):
    def _dict_metadata(
        self,
        *,
        value_list_element_callable_abi: str | None = None,
        value_tuple_element_callable_abis: OptionalCallableAbis | None = None,
    ) -> DictLiteralMetadata:
        return DictLiteralMetadata(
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
        element_tuple_element_callable_abis: OptionalCallableAbis | None = None,
    ) -> ListLiteralMetadata:
        return ListLiteralMetadata(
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
        values: list[MirVar] = []
        self.assertIsNone(
            shared_non_none_value(
                values,
                lambda value: value.tuple_elem_callable_abis,
            )
        )

    def test_missing_first_metadata_is_not_inferred_from_later_values(self) -> None:
        values = [MirVar(name="first"), MirVar(name="second")]
        values[1].tuple_elem_callable_abis = ("clean",)

        self.assertIsNone(
            shared_non_none_value(
                values,
                lambda value: value.tuple_elem_callable_abis,
            )
        )

    def test_equal_non_none_metadata_is_returned_for_one_shot_iterable(self) -> None:
        first = MirVar(name="first", tuple_elem_callable_abis=("clean", None))
        second = MirVar(name="second", tuple_elem_callable_abis=("clean", None))
        values = (value for value in (first, second))

        self.assertEqual(
            shared_non_none_value(
                values,
                lambda value: value.tuple_elem_callable_abis,
            ),
            ("clean", None),
        )

    def test_different_metadata_has_no_consensus(self) -> None:
        values = [
            MirVar(name="first", tuple_elem_callable_abis=("clean",)),
            MirVar(name="second", tuple_elem_callable_abis=(None,)),
        ]

        self.assertIsNone(
            shared_non_none_value(
                values,
                lambda value: value.tuple_elem_callable_abis,
            )
        )

    def test_dict_metadata_accepts_storage_or_nested_clean_candidate(self) -> None:
        empty = self._dict_metadata()
        nested = self._dict_metadata(value_tuple_element_callable_abis=("clean",))

        self.assertFalse(empty.allows_clean_lowering(None))
        self.assertTrue(nested.allows_clean_lowering(None))
        self.assertTrue(empty.allows_clean_lowering(CallableStorageAbi.callable()))

    def test_dict_metadata_preserves_legacy_field_names(self) -> None:
        metadata = self._dict_metadata(
            value_list_element_callable_abi="clean",
            value_tuple_element_callable_abis=("clean", None),
        )
        metadata.value_callable_abi = "clean"

        fields = metadata.as_legacy_fields()

        self.assertEqual(fields.get("value_callable_abi"), "clean")
        self.assertEqual(fields.get("value_list_elem_callable_abi"), "clean")
        self.assertEqual(
            fields.get("value_tuple_elem_callable_abis"),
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

        self.assertEqual(fields.get("elem_callable_abi"), "clean")
        self.assertEqual(fields.get("elem_list_elem_callable_abi"), "clean")
        self.assertEqual(
            fields.get("elem_tuple_elem_callable_abis"),
            ("clean", None),
        )


if __name__ == "__main__":
    _ = unittest.main()
