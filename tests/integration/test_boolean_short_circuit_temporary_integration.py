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


class BooleanShortCircuitTemporaryIntegrationTests(unittest.TestCase):
    """Temporaries owned on the right-hand side of a condition must be cleaned up by lexical scope."""

    def test_conditional_vref_temporary_lives_until_enclosing_scope_exit(self) -> None:
        result = _run(
            """
            constructed: int64 = 0
            destroyed: int64 = 0

            class Base:
                @interface
                def value(self) -> int64: ...

            class Tracked(Base):
                def __init__(self):
                    global constructed
                    constructed = constructed + 1
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                def value(self) -> int64:
                    return 1

            def inspect(value: vref[Base]) -> bool:
                return value.value() == 1

            def evaluate(flag: bool) -> int64:
                result = flag and inspect(vref[Base](Tracked()))
                if result:
                    return constructed * 10 + destroyed
                return constructed * 10 + destroyed

            def main() -> int64:
                skipped = evaluate(False)
                executed = evaluate(True)
                return skipped + executed * 10 + destroyed
            """,
            "short_circuit_temporary_lifetime",
        )
        self.assertEqual(result, 101)

    def test_repeated_conditional_temporaries_are_cleaned_at_scope_exit(self) -> None:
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

            def evaluate() -> int64:
                index = 0
                while index < 3 and inspect(vref[Base](Tracked())):
                    index = index + 1
                return destroyed

            def main() -> int64:
                before_exit = evaluate()
                return before_exit * 10 + destroyed
            """,
            "short_circuit_loop_temporary_lifetime",
        )
        self.assertEqual(result, 3)

    def test_conditional_temporary_is_cleaned_when_rhs_throws(self) -> None:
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

            def fail(value: vref[Base]) -> bool:
                raise ValueError("expected")

            def evaluate(flag: bool) -> bool:
                return flag and fail(vref[Base](Tracked()))

            def main() -> int64:
                skipped = evaluate(False)
                try:
                    evaluate(True)
                except ValueError:
                    return destroyed
                return 0
            """,
            "short_circuit_temporary_unwind",
        )
        self.assertEqual(result, 1)
