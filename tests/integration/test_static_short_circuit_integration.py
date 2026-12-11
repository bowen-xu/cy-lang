"""Verify statically provable short-circuit paths and LHS side effects."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source

_PRELUDE = """
constructed: int64 = 0
called: int64 = 0
calls: int64 = 0
class Base:
    @interface
    def value(self) -> int64: ...
class Tracked(Base):
    def __init__(self):
        global constructed
        constructed = constructed + 1
    def __del__(self):
        pass
    def value(self) -> int64:
        return 1
def inspect(value: vref[Base]) -> bool:
    return value.value() == 1
def touch() -> int64:
    global called
    called = called + 1
    return called
def mark() -> bool:
    global calls
    calls = calls + 1
    return True
"""


class StaticShortCircuitIntegrationTests(unittest.TestCase):
    """Unreachable RHS produces no owner, while LHS must still be evaluated in original order."""

    def _assert_execution(
        self, source: str, name: str, *, native: bool = False
    ) -> None:
        source = _PRELUDE + textwrap.dedent(source)
        _, ir = compile_source(source)
        result = run_linked_main_result_isolated(ir, module_name=name)
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)
        if not native or not check_in_process_linker_capabilities().available:
            return
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            entry = directory / "main.cy"
            executable = directory / "program"
            _ = entry.write_text(source.lstrip(), encoding="utf-8")
            build = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "build",
                    str(entry),
                    "-o",
                    str(executable),
                ],
                cwd=Path(__file__).resolve().parents[2],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            result = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(result.returncode, 42, result.stderr)

    def test_literal_short_circuit_skips_owned_rhs(self) -> None:
        self._assert_execution(
            """
            def main() -> int64:
                a: bool = False and inspect(vref[Base](Tracked()))
                b: bool = True or inspect(vref[Base](Tracked()))
                if not a and b and constructed == 0:
                    return 42
                return 0
        """,
            "static_short_literal",
            native=True,
        )

    def test_static_isinstance_preserves_left_side_effects(self) -> None:
        self._assert_execution(
            """
            def main() -> int64:
                a = isinstance(touch(), str) and inspect(vref[Base](Tracked()))
                b = isinstance(touch(), int64) or inspect(vref[Base](Tracked()))
                if not a and b and constructed == 0 and called == 2:
                    return 42
                return 0
        """,
            "static_short_side_effects",
            native=True,
        )

    def test_static_left_exception_still_unwinds(self) -> None:
        self._assert_execution(
            """
            def fail() -> int64:
                raise ValueError("left failed")
            def evaluate() -> bool:
                return isinstance(fail(), str) and inspect(vref[Base](Tracked()))
            def main() -> int64:
                try:
                    evaluate()
                except ValueError:
                    if constructed == 0:
                        return 42
                return 0
        """,
            "static_short_left_unwind",
            native=True,
        )

    def test_generic_specialization_returns_bool_and_skips_rhs(self) -> None:
        self._assert_execution(
            """
            def choose(value):
                return isinstance(value, str) and inspect(vref[Base](Tracked()))
            def main() -> int64:
                result: bool = choose(1)
                if not result and constructed == 0:
                    return 42
                return 0
        """,
            "static_short_generic",
        )

    def test_variant_narrowing_skips_owned_rhs(self) -> None:
        self._assert_execution(
            """
            def choose(value: variant[int64, str]) -> bool:
                if isinstance(value, int64):
                    return isinstance(value, str) and inspect(vref[Base](Tracked()))
                return True
            def main() -> int64:
                if not choose(1) and choose("a") and constructed == 0:
                    return 42
                return 0
        """,
            "static_short_narrowing",
        )

    def test_nested_static_and_or(self) -> None:
        self._assert_execution(
            """
            def main() -> int64:
                left: bool = (False and inspect(vref[Base](Tracked()))) or (True or inspect(vref[Base](Tracked())))
                right: bool = not (True or inspect(vref[Base](Tracked()))) and inspect(vref[Base](Tracked()))
                if left and not right and constructed == 0:
                    return 42
                return 0
        """,
            "static_short_nested",
        )

    def test_runtime_variant_test_does_not_fold_branch(self) -> None:
        self._assert_execution(
            """
            def evaluate(value: variant[int64, str]) -> bool:
                return isinstance(value, int64) and mark()
            def main() -> int64:
                first = evaluate(5)
                second = evaluate("text")
                if first and not second and calls == 1:
                    return 42
                return 0
        """,
            "static_short_variant_dynamic",
        )

    def test_exception_record_isinstance_remains_dynamic(self) -> None:
        self._assert_execution(
            """
            def evaluate() -> int64:
                try:
                    raise ValueError("expected")
                except Exception as error:
                    match_value = isinstance(error, ValueError) and mark()
                    match_other = isinstance(error, TypeError) and mark()
                    if match_value and not match_other:
                        return calls
                    return 0
                return 0
            def main() -> int64:
                if evaluate() == 1:
                    return 42
                return 0
        """,
            "static_short_exception_record",
        )

    def test_constant_arithmetic_proof_does_not_change_execution(self) -> None:
        self._assert_execution(
            """
            def unused() -> bool:
                return (1 // 0 == 0) or True
            def direct() -> bool:
                return (1 // 0 == 0) or True
            def separated() -> bool:
                value = 1 // 0 == 0
                return value or True
            def overflow() -> bool:
                return (9223372036854775807 + 1 > 0) or mark()
            def main() -> int64:
                skipped = False and (1 // 0 == 0)
                if not skipped and direct() == separated() and overflow() and calls == 1:
                    return 42
                return 0
        """,
            "static_short_arithmetic",
            native=True,
        )

    def test_nominal_class_isinstance_keeps_dispatch(self) -> None:
        self._assert_execution(
            """
            class Child(Base):
                def __init__(self):
                    pass
            class Other:
                def __init__(self):
                    pass
            def main() -> int64:
                child = Child()
                other = Other()
                a = isinstance(child, Base) or mark()
                b = isinstance(child, Other) and mark()
                c = isinstance(other, Child) and mark()
                if a and not b and not c and calls == 0:
                    return 42
                return 0
        """,
            "static_short_nominal",
        )

    def test_needed_and_dynamic_rhs_still_enforce_lifetime_boundary(self) -> None:
        for index, (declaration, expected_constructed) in enumerate(
            (
                ("return True and inspect(vref[Base](Tracked()))", 1),
                ("return False or inspect(vref[Base](Tracked()))", 1),
                ("return flag and inspect(vref[Base](Tracked()))", 0),
            )
        ):
            with self.subTest(declaration=declaration):
                self._assert_execution(
                    f"""
                    def evaluate(flag: bool) -> bool:
                        {declaration}
                    def main() -> int64:
                        ok = evaluate(False)
                        if constructed == {expected_constructed} and (ok or {expected_constructed} == 0):
                            return 42
                        return constructed
                """,
                    f"static_short_tracked_{index}",
                )
