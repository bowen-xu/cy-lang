"""Verify nullable reference and bare return rules in explicit return constraints."""

from __future__ import annotations

import unittest
from typing import override

from cyc.hir.module_load_errors import ModuleLoadError
from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source


class NullableReturnIntegrationTests(unittest.TestCase):
    """Verify branch ordering and constraint checks for nullable reference returns."""

    @override
    def setUp(self) -> None:
        reset_jit_state()

    def test_ref_return_accepts_none_in_both_branch_orders(self) -> None:
        _, ir = compile_source(
            """
            def first(flag: bool, value: ref[int64]) -> ref[int64]:
                if flag:
                    return value
                return None

            def second(flag: bool, value: ref[int64]) -> ref[int64]:
                if flag:
                    return None
                return value

            def main() -> int64:
                value = 7
                empty_one = first(False, ref(value))
                empty_two = second(True, ref(value))
                present_one = first(True, ref(value))
                present_two = second(False, ref(value))
                if empty_one == None and empty_two == None:
                    return present_one() + present_two()
                return 0
            """
        )
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "nullable_ref_returns"), 14
        )

    def test_bare_return_is_rejected_by_explicit_ref_constraint(self) -> None:
        with self.assertRaises(ModuleLoadError):
            _ = compile_source(
                """
                def invalid(flag: bool, value: ref[int64]) -> ref[int64]:
                    if flag:
                        return value
                    return
                def main() -> int64:
                    return 0
                """
            )

    def test_none_is_rejected_by_explicit_cref_constraint(self) -> None:
        with self.assertRaises(ModuleLoadError):
            _ = compile_source(
                """
                def invalid(value: cref[int64]) -> cref[int64]:
                    if value() > 0:
                        return value
                    return None
                def main() -> int64:
                    return 0
                """
            )

    def test_none_is_rejected_by_explicit_numeric_constraint(self) -> None:
        with self.assertRaises(ModuleLoadError):
            _ = compile_source(
                """
                def invalid(flag: bool) -> int64:
                    if flag:
                        return 1
                    return None
                def main() -> int64:
                    return 0
                """
            )

    def test_inferred_none_and_value_returns_remain_invalid(self) -> None:
        for returns in (
            "if flag:\n        return 1\n    return None",
            "if flag:\n        return None\n    return 1",
        ):
            with (
                self.subTest(returns=returns),
                self.assertRaisesRegex(
                    ModuleLoadError, "Cannot mix bare return and value return"
                ),
            ):
                _ = compile_source(
                    "def invalid(flag: bool):\n    "
                    + returns
                    + "\n\ndef main() -> int64:\n    return 0\n"
                )
