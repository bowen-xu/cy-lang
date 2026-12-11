"""Verify evaluation order and exception boundaries of boolean operations."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


def _run(source: str, module_name: str) -> int:
    _, ir = compile_source(source)
    result = run_linked_main_result_isolated(ir, module_name=module_name)
    if result.stderr:
        raise AssertionError(result.stderr)
    return result.returncode


class BooleanShortCircuitIntegrationTests(unittest.TestCase):
    """Verify whether the right operand executes via full compilation and LLJIT."""

    def test_dynamic_operands_evaluate_right_only_when_needed(self) -> None:
        result = _run(
            """
            calls: int64 = 0

            def mark(value: bool) -> bool:
                global calls
                calls = calls + 1
                return value

            def conjunction(left: bool, right: bool) -> bool:
                return left and mark(right)

            def disjunction(left: bool, right: bool) -> bool:
                return left or mark(right)

            def main() -> int64:
                first = conjunction(False, True)
                second = disjunction(True, False)
                third = conjunction(True, True)
                fourth = disjunction(False, False)
                if not first and second and third and not fourth:
                    return calls
                return 99
            """,
            "short_circuit_values",
        )
        self.assertEqual(result, 2)

    def test_skipped_trapping_rhs_and_nested_conditions(self) -> None:
        result = _run(
            """
            def check(text: str, index: int64) -> bool:
                return index < len(text) and text.byte_at(index) == 97

            def main() -> int64:
                text = "a"
                index = 1
                if check(text, index) or (index == 1 and check(text, 0)):
                    return 42
                return 0
            """,
            "short_circuit_trap",
        )
        self.assertEqual(result, 42)

    def test_skipped_rhs_does_not_throw_but_required_rhs_unwinds(self) -> None:
        result = _run(
            """
            def explode() -> bool:
                raise ValueError("expected")

            def evaluate(flag: bool) -> bool:
                return flag and explode()

            def main() -> int64:
                skipped = evaluate(False)
                try:
                    value = evaluate(True)
                except ValueError:
                    if skipped == False:
                        return 42
                return 0
            """,
            "short_circuit_unwind",
        )
        self.assertEqual(result, 42)

    def test_bitwise_operators_still_evaluate_both_operands(self) -> None:
        result = _run(
            """
            calls: int64 = 0

            def mark(value: bool) -> bool:
                global calls
                calls = calls + 1
                return value

            def main() -> int64:
                left = False
                right = True
                first = left & mark(True)
                second = right | mark(False)
                if first == False and second == True:
                    return calls
                return 99
            """,
            "bitwise_eager",
        )
        self.assertEqual(result, 2)

    def test_conditional_owned_temporary_is_rejected_until_lifetime_is_tracked(
        self,
    ) -> None:
        result = _run(
            """
            destroyed: int64 = 0

            class Base:
                @interface
                def value(self) -> int64: ...

            class Tracked(Base):
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                def value(self) -> int64:
                    return 1

            def inspect(value: vref[Base]) -> bool:
                return value.value() == 1

            def evaluate(flag: bool) -> bool:
                return flag and inspect(vref[Base](Tracked()))

            def main() -> int64:
                a = evaluate(False)
                d0 = destroyed
                b = evaluate(True)
                d1 = destroyed
                if not a and b and d0 == 0 and d1 == 1:
                    return 42
                return d0 * 10 + d1
            """,
            "conditional_owned_temp_tracked",
        )
        self.assertEqual(result, 42)
