"""MIR constructor metadata 共识计算测试。"""

import unittest
from types import SimpleNamespace

from cyc.mir.expression_constructors import _shared_non_none_attribute


class ExpressionConstructorMetadataTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
