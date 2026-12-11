"""Verify preserving owned elements that may share storage with the target before slice overwrite."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class OwnedSliceAliasIntegrationTests(unittest.TestCase):
    """The right-hand side of a nested container slice may share elements with the target."""

    def test_self_assignment_retains_nested_elements_before_cleanup(self) -> None:
        _, ir = compile_source(
            """
            def main() -> int64:
                values: list[list[int64]] = [[40, 2], [7]]
                values[:] = values
                return values[0][0] + values[0][1]
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="nested_slice_self")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)

    def test_extended_self_assignment_retains_before_destroying_replaced_values(self) -> None:
        _, ir = compile_source(
            """
            def main() -> int64:
                values: list[list[int64]] = [[40], [2]]
                values[::-1] = values
                return values[1][0] + values[0][0]
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="nested_slice_reverse")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)

    def test_empty_forward_slice_preserves_existing_owned_elements(self) -> None:
        cases = {
            "insert": "[[1]]",
            "empty": "[]",
        }
        for name, replacement in cases.items():
            with self.subTest(name=name):
                _, ir = compile_source(
                    f"""
                    def main() -> int64:
                        values: list[list[int64]] = [[1], [2], [39]]
                        values[2:1] = {replacement}
                        return values[0][0] + values[1][0] + values[len(values) - 1][0]
                    """
                )
                result = run_linked_main_result_isolated(
                    ir, module_name="nested_empty_slice_" + name
                )
                self.assertFalse(result.stderr, result.stderr)
                self.assertEqual(result.returncode, 42)
