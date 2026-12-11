"""Verify that containers do not destroy borrowed reference targets."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class BorrowedContainerCleanupIntegrationTests(unittest.TestCase):
    """Reference containers only free their own storage and do not own the referenced objects."""

    def test_reference_containers_do_not_destroy_referents(self) -> None:
        source_prefix = """
            destroyed: int64 = 0
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
            def inspect(item: ref[Item]) -> int64:
        """
        containers = {
            "list": "values: list[ref[Item]] = [item]",
            "dict": "values: dict[int64, ref[Item]] = {1: item}",
        }
        source_suffix = """
                return destroyed
            def main() -> int64:
                item: ref[Item] = new Item()
                before = inspect(item)
                after = destroyed
                del item
                return before * 100 + after * 10 + destroyed
        """
        for name, declaration in containers.items():
            with self.subTest(container=name):
                source = (
                    source_prefix.rstrip()
                    + "\n                "
                    + declaration
                    + "\n"
                    + source_suffix
                )
                _, ir = compile_source(source)
                result = run_linked_main_result_isolated(
                    ir, module_name=f"borrowed_{name}"
                )
                self.assertFalse(result.stderr, result.stderr)
                self.assertEqual(result.returncode, 1)

    def test_vref_container_does_not_destroy_borrowed_target(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                @interface
                def value(self) -> int64:
                    return 1
            def inspect(item: ref[Item]) -> int64:
                values: list[vref[Item]] = [vref[Item](item)]
                return values[0].value()
            def main() -> int64:
                item: ref[Item] = new Item()
                value = inspect(item)
                before = destroyed
                del item
                return value + before * 10 + destroyed
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="borrowed_vref")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 2)
