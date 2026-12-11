"""Verify the effect of match guards on control-flow merging and exception eligibility."""

from __future__ import annotations

import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.compiler import CompileError, compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_GATES = ("off", "audit", "enforce", "apply")

_PAYLOAD_PREFIX = """
class MyError(Exception):
    code: int64
    def __init__(self, code: int64):
        self.code = code
class OtherError(Exception):
    code: int64
    def __init__(self, code: int64):
        self.code = code
def fail(flag: bool):
    if flag:
        raise MyError(42)
    raise OtherError(9)
def read_payload(e: ExceptionRecord) -> int64:
    p = ref[MyError].unsafe_cast(e.payload)
    return p().code
def yes() -> bool:
    return True
def handled(flag: bool) -> int64:
    try:
        fail(flag)
    except Exception as e:
        match e.payload == None:
{cases}
        copied = e
        return read_payload(copied)
    return 3
def main() -> int64:
    return handled(True)
"""


class MatchGuardCoverageIntegrationTests(unittest.TestCase):
    """Treat only provable guards as non-fallthrough matches."""

    def _compile(self, source: str, gate: str) -> str:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            path = directory / "main.cy"
            _ = path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
            return compile_file(
                str(path),
                search_paths=[str(directory), "."],
                compiled={},
                typeflow_return_gate=gate,
            )

    def _assert_returns(
        self, source: str, expected: int, *, gates: tuple[str, ...] = _GATES
    ) -> None:
        for gate in gates:
            with self.subTest(gate=gate):
                result = run_linked_main_result_isolated(self._compile(source, gate))
                self.assertEqual(result.returncode, expected, result.stderr)

    def _assert_rejected(
        self, source: str, message: str, *, gates: tuple[str, ...] = _GATES
    ) -> None:
        for gate in gates:
            with self.subTest(gate=gate):
                expected = message
                if gate == "apply" and message == "Variable used before assignment":
                    expected += "|not definitely initialized"
                with self.assertRaisesRegex(CompileError, expected):
                    _ = self._compile(source, gate)

    def test_fallthrough_guard_and_unreached_division(self) -> None:
        self._assert_returns(
            """
            def main() -> int64:
                value: int64
                match 1:
                    case 0 if 1 // 0 == 0:
                        return 9
                    case _ if False:
                        pass
                    case _:
                        value = 42
                return value
            """,
            42,
        )

    def test_false_guard_return_does_not_hide_following_statements(self) -> None:
        self._assert_returns(
            """
            def main() -> int64:
                match 1:
                    case _ if False:
                        return 9
                answer = 42
                return answer
            """,
            42,
        )

    def test_overflow_expression_is_unknown_and_cannot_prove_assignment(self) -> None:
        for op in (">", "<"):
            with self.subTest(operator=op):
                self._assert_rejected(
                    f"""
                    def main() -> int64:
                        value: int64
                        match 1:
                            case _ if 9223372036854775807 + 1 {op} 0:
                                value = 42
                        return value
                    """,
                    "Variable used before assignment",
                )

    def test_const_reference_can_be_mutated(self) -> None:
        self._assert_rejected(
            """
            def main() -> int64:
                flag: const[bool] = True
                pointer: ref[bool] = ref(flag)
                pointer() = False
                value: int64
                match 1:
                    case _ if flag:
                        value = 42
                return value
            """,
            "Variable used before assignment",
            gates=_GATES[:3],
        )

    def test_const_reference_mutation_observed_by_guard(self) -> None:
        self._assert_returns(
            """
            def main() -> int64:
                flag: const[bool] = True
                pointer: ref[bool] = ref(flag)
                pointer() = False
                match 1:
                    case _ if flag:
                        return 42
                    case _:
                        return 7
            """,
            7,
            gates=_GATES[:3],
        )

    def test_const_guard_is_unknown_without_immutability_proof(self) -> None:
        self._assert_rejected(
            """
            def main() -> int64:
                flag: const[bool] = True
                value: int64
                match 1:
                    case _ if flag:
                        value = 42
                return value
            """,
            "Variable used before assignment",
        )

    def test_complementary_pure_guards_cover_same_declaration(self) -> None:
        self._assert_returns(
            """
            def evaluate(flag: bool) -> int64:
                value: int64
                match 1:
                    case _ if flag:
                        value = 1
                    case _ if not flag:
                        value = 42
                return value
            def main() -> int64:
                if evaluate(True) != 1:
                    return 0
                return evaluate(False)
            """,
            42,
        )

    def test_different_boolean_declarations_do_not_prove_exhaustiveness(self) -> None:
        self._assert_rejected(
            """
            def evaluate(first: bool, second: bool) -> int64:
                value: int64
                match 1:
                    case _ if first:
                        value = 1
                    case _ if not second:
                        value = 42
                return value
            def main() -> int64:
                return evaluate(False, True)
            """,
            "Variable used before assignment",
        )

    def test_false_guard_cannot_supply_break_assignment(self) -> None:
        self._assert_rejected(
            """
            def main() -> int64:
                value: int64
                while True:
                    match 1:
                        case _ if False:
                            value = 42
                            break
                    break
                return value
            """,
            "Variable used before assignment",
        )

    def test_guard_side_effect_runs_once_when_result_is_proven_true(self) -> None:
        self._assert_returns(
            """
            calls: int64 = 0
            def no() -> bool:
                global calls
                calls = calls + 1
                return False
            def main() -> int64:
                value: int64
                match 1:
                    case _ if no() or True:
                        value = 42
                if calls == 1:
                    return value
                return 0
            """,
            42,
        )

    def test_guard_exception_is_not_eliminated(self) -> None:
        self._assert_returns(
            """
            calls: int64 = 0
            def fail() -> bool:
                global calls
                calls = calls + 1
                raise ValueError("guard")
            def main() -> int64:
                try:
                    match 1:
                        case _ if fail() or True:
                            return 1
                except ValueError:
                    if calls == 1:
                        return 42
                return 0
            """,
            42,
        )

    def test_intervening_guard_can_change_the_boolean(self) -> None:
        self._assert_rejected(
            """
            def mutate(value: ref[bool]) -> bool:
                value() = True
                return False
            def evaluate(flag: bool) -> int64:
                value: int64
                match 1:
                    case _ if flag:
                        value = 1
                    case _ if mutate(ref(flag)):
                        value = 2
                    case _ if not flag:
                        value = 42
                return value
            def main() -> int64:
                return evaluate(False)
            """,
            "Variable used before assignment",
            gates=_GATES[:3],
        )

    def test_payload_access_needs_coverage_for_both_boolean_values(self) -> None:
        for cases in (
            (
                "            case True if False:\n                return 1\n"
                "            case False if False:\n                return 2"
            ),
            (
                "            case True:\n                return 1\n"
                "            case False if False:\n                return 2"
            ),
            (
                "            case True if yes():\n                return 1\n"
                "            case False:\n                return 2"
            ),
        ):
            with self.subTest(cases=cases):
                self._assert_rejected(
                    _PAYLOAD_PREFIX.format(cases=cases),
                    "payload unsafe_cast from a catch-all binding",
                    gates=_GATES[:3],
                )

    def test_payload_match_preserves_provably_exhaustive_guards(self) -> None:
        for cases in (
            (
                "            case True:\n                return 1\n"
                "            case False:\n                return 2"
            ),
            (
                "            case True if False or True:\n                return 1\n"
                "            case False:\n                return 2"
            ),
            (
                "            case True if flag:\n                return 1\n"
                "            case True if not flag:\n                return 1\n"
                "            case False:\n                return 2"
            ),
        ):
            with self.subTest(cases=cases):
                self._assert_returns(
                    _PAYLOAD_PREFIX.format(cases=cases), 2, gates=_GATES[:3]
                )
