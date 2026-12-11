"""Verify value-copy isolation for owned fields of an exception class."""

from __future__ import annotations

import unittest
from textwrap import dedent, indent

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class ExceptionClassOwnedFieldTests(unittest.TestCase):
    """Value copying of an exception class should follow regular class resource ownership."""

    def test_class_owned_field_copies_are_independent(self) -> None:
        cases = {
            "local": """
                copy = item()
                copy.values[0] = 4
            """,
            "parameter": """
                mutate(item())
            """,
            "field": """
                holder = new Holder(item)
                holder.issue.values[0] = 4
                del holder
            """,
        }
        for name, operations in cases.items():
            with self.subTest(boundary=name):
                source = dedent(
                    """
                    class Problem(Exception):
                        values: list[int64]
                        def __init__(self):
                            self.values = [42]
                    class Holder:
                        issue: Problem
                        def __init__(self, original: ref[Problem]):
                            self.issue = original()
                    def mutate(value: Problem):
                        value.values[0] = 4
                    def main() -> int64:
                        item = new Problem()
                    """
                )
                source += indent(dedent(operations).strip(), "    ") + "\n"
                source += "    result = item.values[0]\n    del item\n    return result\n"
                _, ir = compile_source(source)
                result = run_linked_main_result_isolated(
                    ir, module_name=f"exception_owned_copy_{name}"
                )
                self.assertFalse(result.stderr, result.stderr)
                self.assertEqual(result.returncode, 42)

    def test_returned_exception_class_keeps_owned_fields(self) -> None:
        _, ir = compile_source(
            """
            class Problem(Exception):
                values: list[int64]
                def __init__(self):
                    self.values = [42]
            def make() -> Problem:
                item = Problem()
                return item
            def main() -> int64:
                item = make()
                return item.values[0]
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="exception_owned_return")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)

    def test_container_copy_keeps_original_exception_fields_independent(self) -> None:
        _, ir = compile_source(
            """
            class Problem(Exception):
                values: list[int64]
                def __init__(self):
                    self.values = [42]
            def main() -> int64:
                item = new Problem()
                copies: list[Problem] = [item()]
                copies[0].values[0] = 4
                answer = item.values[0]
                del item
                return answer
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="exception_owned_list")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)
