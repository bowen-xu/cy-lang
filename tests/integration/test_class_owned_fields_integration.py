"""Verify copying and returning class values that own container fields."""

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


class ClassOwnedFieldsIntegrationTests(unittest.TestCase):
    """Check field value semantics via real compilation and standalone execution."""

    def test_constructor_finally_cleans_initialized_field(self) -> None:
        """Cleanup of initialized fields on failed construction must not depend on other local owners."""
        prefix = """\
destroyed: int64 = 0
class Tracked:
    def __init__(self):
        pass
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
def fail():
    raise ValueError("bad")
class HolderBASE:
    value: Tracked
    def __init__(self):
        self.value = Tracked()
"""
        suffix = """\
def main() -> int64:
    try:
        item = Holder()
    except ValueError:
        return destroyed
    return 9
"""
        bodies = (
            ("direct", "        fail()\n", 1),
            (
                "finally",
                """\
        try:
            fail()
        finally:
            flag = 1
""",
                1,
            ),
            (
                "finally_with_local",
                """\
        guard = Tracked()
        try:
            fail()
        finally:
            flag = 1
""",
                2,
            ),
        )
        for base in ("", "(Exception)"):
            for name, body, expected in bodies:
                with self.subTest(base=base, path=name):
                    source = prefix.replace("BASE", base) + body + suffix
                    result = _run(source, f"constructor_finally_{name}")
                    self.assertEqual(result, expected)

    def test_class_copy_has_independent_container(self) -> None:
        result = _run(
            """
            class Box:
                values: list[int64]

                def __init__(self, values: list[int64]):
                    self.values = values

            def main() -> int64:
                source: list[int64] = [1, 2]
                original = Box(source)
                copied = original
                copied.values[0] = 9
                copied.values.append(3)
                if original.values[0] == 1 and len(original.values) == 2:
                    return copied.values[0] + len(copied.values) * 11
                return 0
            """,
            "class_container_copy",
        )
        self.assertEqual(result, 42)

    def test_class_return_keeps_fields_after_source_cleanup(self) -> None:
        result = _run(
            """
            class Box:
                values: list[int64]

                def __init__(self, values: list[int64]):
                    self.values = values

            def make() -> Box:
                values: list[int64] = [40, 2]
                box = Box(values)
                return box

            def main() -> int64:
                box = make()
                return box.values[0] + box.values[1]
            """,
            "class_container_return",
        )
        self.assertEqual(result, 42)

    def test_nested_class_copy_recursively_owns_container(self) -> None:
        result = _run(
            """
            class Box:
                values: list[int64]

                def __init__(self, values: list[int64]):
                    self.values = values

            class Holder:
                box: Box

                def __init__(self, box: Box):
                    self.box = box

            def main() -> int64:
                values: list[int64] = [1]
                box = Box(values)
                original = Holder(box)
                copied = original
                copied.box.values[0] = 42
                if original.box.values[0] == 1:
                    return copied.box.values[0]
                return 0
            """,
            "nested_class_container_copy",
        )
        self.assertEqual(result, 42)

    def test_class_copy_recursively_copies_dictionary_lists(self) -> None:
        result = _run(
            """
            class Holder:
                values: dict[str, list[int64]]

                def __init__(self):
                    self.values = {"key": [1, 2]}

            def main() -> int64:
                original = Holder()
                copied = original
                copied.values["key"][0] = 40
                if original.values["key"][0] == 1:
                    return copied.values["key"][0] + copied.values["key"][1]
                return 0
            """,
            "class_nested_dictionary_copy",
        )
        self.assertEqual(result, 42)

    def test_list_of_class_values_recursively_copies_owned_fields(self) -> None:
        result = _run(
            """
            class Box:
                values: list[int64]

                def __init__(self, values: list[int64]):
                    self.values = values

            class Holder:
                boxes: list[Box]

                def __init__(self, box: Box):
                    self.boxes = [box]

            def main() -> int64:
                values: list[int64] = [1]
                box = Box(values)
                original = Holder(box)
                copied = original
                copied.boxes[0].values[0] = 42
                if original.boxes[0].values[0] == 1:
                    return copied.boxes[0].values[0]
                return 0
            """,
            "class_list_of_class_copy",
        )
        self.assertEqual(result, 42)

    def test_class_reassignment_and_self_assignment_keep_owned_values_valid(
        self,
    ) -> None:
        result = _run(
            """
            class Box:
                values: list[int64]

                def __init__(self, values: list[int64]):
                    self.values = values

            def main() -> int64:
                first: list[int64] = [1, 2]
                second: list[int64] = [40, 2]
                original = Box(second)
                copied = Box(first)
                copied = original
                original = original
                copied.values[0] = 5
                return original.values[0] + original.values[1]
            """,
            "class_owned_self_assignment",
        )
        self.assertEqual(result, 42)
