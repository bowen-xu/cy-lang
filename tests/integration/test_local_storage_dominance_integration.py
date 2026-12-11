"""Verify that local storage used across control flow dominates all accesses."""

from __future__ import annotations

import unittest
from typing import override

from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source


class LocalStorageDominanceIntegrationTests(unittest.TestCase):
    """Verify that local bindings inside loops can be reassigned in subsequent control flow."""

    @override
    def setUp(self) -> None:
        reset_jit_state()

    def test_binding_first_seen_in_loop_is_available_after_zero_or_more_iterations(
        self,
    ) -> None:
        _, ir = compile_source(
            """
            def compute(limit: int64) -> int64:
                index = 0
                while index < limit:
                    cursor = index
                    index = index + 1
                cursor = 4
                return cursor

            def main() -> int64:
                return compute(0) * 10 + compute(3)
            """
        )
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "loop_local_storage"), 44
        )

    def test_loop_local_class_overwrites_each_iteration_and_survives_until_return(
        self,
    ) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Guard:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def run() -> int64:
                index = 0
                while index < 3:
                    guard = Guard()
                    index = index + 1
                    if index == 2:
                        continue
                return destroyed

            def main() -> int64:
                after_loop = run()
                return after_loop * 10 + destroyed
            """
        )
        # Overwriting old values in iters 2 and 3 destroys 1 each (destroyed == 2 after loop); final object destroys on run return (== 3).
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "loop_local_cleanup"), 23
        )
