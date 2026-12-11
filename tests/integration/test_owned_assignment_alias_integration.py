"""Verify owned value lifetimes when assignment source and target alias."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class OwnedAssignmentAliasIntegrationTests(unittest.TestCase):
    def test_owned_aggregate_self_assignment(self) -> None:
        cases = {
            "list": """
                def main() -> int64:
                    xs: list[int64] = [40, 2]
                    alias = ref(xs)
                    xs = alias()
                    return xs[0] + xs[1]
            """,
            "dictionary": """
                def main() -> int64:
                    xs: dict[int64, int64] = {1: 42}
                    xs = xs
                    return xs[1]
            """,
            "set": """
                def main() -> int64:
                    xs: set[int64] = {1, 2}
                    xs = xs
                    return len(xs) + 40
            """,
            "tuple": """
                def main() -> int64:
                    xs: tuple[list[int64], int64] = ([40, 2], 1)
                    xs = xs
                    return xs[0][0] + xs[0][1]
            """,
            "array": """
                def main() -> int64:
                    xs: array[list[int64], 1] = array[list[int64], 1]([[40, 2]])
                    xs = xs
                    return xs[0][0] + xs[0][1]
            """,
            "variant": """
                def main() -> int64:
                    xs: variant[list[int64], int64] = [40, 2]
                    xs = xs
                    match xs:
                        case list[int64] as values:
                            return values[0] + values[1]
                        case _:
                            return 0
            """,
            "callable": """
                def make(n: int64) -> callable[[int64], int64]:
                    def add(x: int64) -> int64:
                        return x + n
                    return add
                def main() -> int64:
                    f = make(2)
                    f = f
                    return f(40)
            """,
            "nested_list_element": """
                def main() -> int64:
                    xs: list[list[int64]] = [[40, 2]]
                    xs[0] = xs[0]
                    return xs[0][0] + xs[0][1]
            """,
            "reference_target": """
                def main() -> int64:
                    xs: list[int64] = [40, 2]
                    r = ref(xs)
                    r() = r()
                    return xs[0] + xs[1]
            """,
            "loop_reassignment": """
                def main() -> int64:
                    xs: list[int64] = [1]
                    index = 0
                    while index < 20:
                        xs = [40, 2]
                        xs = xs
                        index = index + 1
                    return xs[0] + xs[1]
            """,
            "dictionary_element": """
                def main() -> int64:
                    xs: dict[int64, list[int64]] = {1: [40, 2]}
                    xs[1] = xs[1]
                    return xs[1][0] + xs[1][1]
            """,
        }
        for name, source in cases.items():
            with self.subTest(name=name):
                _, ir = compile_source(source)
                result = run_linked_main_result_isolated(
                    ir, module_name="owned_alias_" + name
                )
                self.assertFalse(result.stderr, result.stderr)
                self.assertEqual(result.returncode, 42)

    def test_replacement_copies_without_mutating_source(self) -> None:
        _, ir = compile_source("""
            def main() -> int64:
                a: list[int64] = [1]
                b: list[int64] = [40, 2]
                a = b
                a[0] = 5
                return b[0] + b[1]
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="owned_distinct_source"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)

    def test_rhs_failure_preserves_original_value(self) -> None:
        _, ir = compile_source(
            """
            def fail() -> list[int64]:
                raise ValueError("replacement")

            def main() -> int64:
                values: list[int64] = [40, 2]
                try:
                    values = fail()
                except ValueError:
                    return values[0] + values[1]
                return 0
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="owned_rhs_failure")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)
