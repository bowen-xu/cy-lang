"""Verify reading local slots after parameter rebinding."""

from __future__ import annotations

import unittest
from typing import override

from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source


def _run(source: str, module_name: str) -> int:
    _, ir = compile_source(source)
    return jit_execute(link_support_into_module(ir), module_name)


class ParameterStorageIntegrationTests(unittest.TestCase):
    """Verify storage contracts for plain parameters, reference parameters, and captured bindings."""

    @override
    def setUp(self) -> None:
        reset_jit_state()

    def test_reassigned_scalar_parameter_is_read_in_loop_and_after_branch(self) -> None:
        result = _run(
            """
            def count_halves(value: int64) -> int64:
                count = 0
                while count < 10:
                    if value <= 0:
                        break
                    value = value // 2
                    count = count + 1
                return count

            def select(value: int64, change: bool) -> int64:
                if change:
                    value = 3
                return value

            def main() -> int64:
                return count_halves(10) * 100 + select(8, True) * 10 + select(8, False)
            """,
            "parameter_reassignment",
        )
        self.assertEqual(result, 438)

    def test_rebound_reference_parameter_reads_new_target(self) -> None:
        result = _run(
            """
            def read_rebound(first: ref[int64], second: ref[int64]) -> int64:
                first = second
                return first()

            def main() -> int64:
                first = 3
                second = 7
                return read_rebound(ref(first), ref(second))
            """,
            "reference_parameter_rebinding",
        )
        self.assertEqual(result, 7)

    def test_reassigned_float_and_boolean_parameters_keep_current_values(self) -> None:
        result = _run(
            """
            def adjust(value: float64) -> float64:
                value = value + 1.5
                return value

            def invert(value: bool) -> bool:
                value = not value
                return value

            def main() -> int64:
                if adjust(2.5) == 4.0 and invert(False):
                    return 1
                return 0
            """,
            "parameter_scalar_kinds",
        )
        self.assertEqual(result, 1)

    def test_reference_capture_and_method_receiver_keep_identity(self) -> None:
        result = _run(
            """
            class Counter:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def bump(self) -> int64:
                    self.value = self.value + 1
                    return self.value

            def main() -> int64:
                value = 1
                def bump() -> int64:
                    nonlocal value
                    value = value + 1
                    return value
                counter = Counter(3)
                return bump() * 10 + counter.bump()
            """,
            "parameter_capture_receiver",
        )
        self.assertEqual(result, 24)
